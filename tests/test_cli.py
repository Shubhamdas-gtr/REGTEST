"""CLI integration tests via Typer's CliRunner (offline, mock provider)."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from promptgress.cli import app

runner = CliRunner()


@pytest.fixture(autouse=True)
def _run_in_tmp_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The CLI default DB path is relative to cwd; keep test DBs in tmp.
    monkeypatch.chdir(tmp_path)


def write_suite(tmp_path: Path, content: str) -> Path:
    suite = tmp_path / "suite.yaml"
    suite.write_text(content, encoding="utf-8")
    return suite


PASSING_SUITE = """\
name: summarizer
provider: mock/echo
prompt: "Summarize: {text}"
tests:
  - id: has-cat
    vars:
      text: "The cat sat."
    assert:
      - type: contains
        value: "cat"
"""

FAILING_SUITE = PASSING_SUITE.replace('value: "cat"', 'value: "dog"')


def test_run_passing_suite_exits_zero(tmp_path: Path) -> None:
    result = runner.invoke(app, ["run", str(write_suite(tmp_path, PASSING_SUITE))])

    assert result.exit_code == 0, result.output
    assert "PASS" in result.output
    assert "1/1 passed" in result.output


def test_run_failing_suite_exits_one(tmp_path: Path) -> None:
    result = runner.invoke(app, ["run", str(write_suite(tmp_path, FAILING_SUITE))])

    assert result.exit_code == 1, result.output
    assert "FAIL" in result.output
    assert "dog" in result.output


def test_run_missing_file_exits_two_without_traceback(tmp_path: Path) -> None:
    result = runner.invoke(app, ["run", str(tmp_path / "missing.yaml")])

    assert result.exit_code == 2, result.output
    assert "Suite file not found" in result.output
    assert "Traceback" not in result.output


def test_run_missing_variable_exits_two(tmp_path: Path) -> None:
    content = PASSING_SUITE.replace('text: "The cat sat."', "other: x")
    result = runner.invoke(app, ["run", str(write_suite(tmp_path, content))])

    assert result.exit_code == 2, result.output
    assert "Missing variable" in result.output


def test_run_invalid_max_concurrency_exits_two(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "run",
            str(write_suite(tmp_path, PASSING_SUITE)),
            "--max-concurrency",
            "0",
        ],
    )

    assert result.exit_code == 2, result.output
    assert "max_concurrency" in result.output


def test_run_unknown_provider_exits_three(tmp_path: Path) -> None:
    content = PASSING_SUITE.replace("mock/echo", "nope/model")
    result = runner.invoke(app, ["run", str(write_suite(tmp_path, content))])

    assert result.exit_code == 3, result.output
    assert "Unknown provider" in result.output


def test_providers_lists_registered_names() -> None:
    result = runner.invoke(app, ["providers"])

    assert result.exit_code == 0, result.output
    assert "mock" in result.output
    assert "ollama" in result.output


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0, result.output
    assert "run" in result.output
    assert "providers" in result.output


@pytest.mark.parametrize("bad_yaml", ["name: [unclosed\n"])
def test_run_invalid_yaml_exits_two(tmp_path: Path, bad_yaml: str) -> None:
    result = runner.invoke(app, ["run", str(write_suite(tmp_path, bad_yaml))])

    assert result.exit_code == 2, result.output
    assert "Invalid YAML" in result.output
