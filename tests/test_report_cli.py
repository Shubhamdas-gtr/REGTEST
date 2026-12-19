"""Report-command tests: seed runs via CLI, render in each format."""

import json
from pathlib import Path

from typer.testing import CliRunner

from promptgress.cli import app

runner = CliRunner()


def write_suite(
    tmp_path: Path, name: str = "summarizer", expected: str = "cat"
) -> Path:
    suite = tmp_path / f"{name}.yaml"
    suite.write_text(
        f"""\
name: {name}
provider: mock/echo
prompt: "Summarize: {{text}}"
tests:
  - id: has-cat
    vars:
      text: "The cat sat."
    assert:
      - type: contains
        value: "{expected}"
""",
        encoding="utf-8",
    )
    return suite


def seed_run(tmp_path: Path, db_path: Path, **kwargs: str) -> None:
    result = runner.invoke(
        app,
        [
            "run",
            str(write_suite(tmp_path, **kwargs)),
            "--db-path",
            str(db_path),
        ],
    )
    assert result.exit_code in (0, 1), result.output


def invoke_report(db_path: Path, *extra: str):
    return runner.invoke(app, ["report", "--db-path", str(db_path), *extra])


def test_report_defaults_to_markdown(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seed_run(tmp_path, db_path)

    result = invoke_report(db_path)

    assert result.exit_code == 0, result.output
    assert "# Suite run: summarizer" in result.output
    assert "| has-cat | PASS |" in result.output


def test_report_json_format(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seed_run(tmp_path, db_path)

    result = invoke_report(db_path, "--format", "json")

    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["suite_name"] == "summarizer"
    assert data["results"][0]["test_id"] == "has-cat"


def test_report_html_format(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seed_run(tmp_path, db_path)

    result = invoke_report(db_path, "--format", "html")

    assert result.exit_code == 0, result.output
    assert result.output.startswith("<!DOCTYPE html>")
    assert "<title>Suite run: summarizer</title>" in result.output


def test_report_writes_to_output_file(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seed_run(tmp_path, db_path)
    output_path = tmp_path / "reports" / "latest.md"

    result = invoke_report(db_path, "--output", str(output_path))

    assert result.exit_code == 0, result.output
    assert "Report written to" in result.output
    assert output_path.read_text(encoding="utf-8").startswith("# Suite run: summarizer")


def test_report_picks_latest_run_overall(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seed_run(tmp_path, db_path, name="first-suite")
    seed_run(tmp_path, db_path, name="second-suite")

    result = invoke_report(db_path, "--format", "json")

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["suite_name"] == "second-suite"


def test_report_of_failing_run_still_exits_zero(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seed_run(tmp_path, db_path, expected="dog")

    result = invoke_report(db_path)

    assert result.exit_code == 0, result.output
    assert "- Failed: 1" in result.output


def test_report_without_database_exits_two(tmp_path: Path) -> None:
    result = invoke_report(tmp_path / "missing.db")

    assert result.exit_code == 2, result.output
    assert "No runs found" in result.output
    assert "Traceback" not in result.output


def test_report_with_empty_database_exits_two(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    db_path.touch()  # sqlite treats a 0-byte file as an empty database

    result = invoke_report(db_path)

    assert result.exit_code == 2, result.output
    assert "No runs found" in result.output


def test_report_invalid_format_exits_two(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seed_run(tmp_path, db_path)

    result = invoke_report(db_path, "--format", "xml")

    assert result.exit_code == 2, result.output
