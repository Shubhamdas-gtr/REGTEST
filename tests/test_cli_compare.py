"""Compare-command tests: seed a baseline, change suite, compare (offline)."""

from io import StringIO
from pathlib import Path

from rich.console import Console
from typer.testing import CliRunner

from promptgress.cli import app
from promptgress.compare import CaseComparison, SuiteComparison
from promptgress.reporters.terminal import print_comparison_results
from promptgress.store import ResultStore

runner = CliRunner()

SUITE_TEMPLATE = """\
name: summarizer
provider: {provider}
prompt: "{prompt}"
tests:
  - id: has-cat
    vars:
      text: "The cat sat."
    assert:
      - type: contains
        value: "{expected}"
"""


def suite_content(
    provider: str = "mock/echo",
    prompt: str = "Summarize: {text}",
    expected: str = "cat",
) -> str:
    return SUITE_TEMPLATE.format(provider=provider, prompt=prompt, expected=expected)


def write_suite(tmp_path: Path, **kwargs: str) -> Path:
    suite = tmp_path / "suite.yaml"
    suite.write_text(suite_content(**kwargs), encoding="utf-8")
    return suite


def seed_baseline(tmp_path: Path, **kwargs: str) -> Path:
    """Write a suite and save its run as baseline; return the db path."""
    db_path = tmp_path / "regtest.db"
    result = runner.invoke(
        app,
        [
            "run",
            str(write_suite(tmp_path, **kwargs)),
            "--db-path",
            str(db_path),
            "--save-baseline",
        ],
    )
    assert result.exit_code in (0, 1), result.output
    return db_path


def invoke_compare(tmp_path: Path, db_path: Path):
    return runner.invoke(
        app,
        ["compare", str(tmp_path / "suite.yaml"), "--db-path", str(db_path)],
    )


def test_compare_without_baseline_exits_two(tmp_path: Path) -> None:
    write_suite(tmp_path)

    result = runner.invoke(
        app,
        [
            "compare",
            str(tmp_path / "suite.yaml"),
            "--db-path",
            str(tmp_path / "regtest.db"),
        ],
    )

    assert result.exit_code == 2, result.output
    assert "No baseline" in result.output
    assert "Traceback" not in result.output


def test_compare_unchanged_exits_zero_without_warning(tmp_path: Path) -> None:
    db_path = seed_baseline(tmp_path)

    result = invoke_compare(tmp_path, db_path)

    assert result.exit_code == 0, result.output
    assert "unchanged" in result.output
    assert "prompt has changed" not in result.output


def test_compare_regression_exits_one(tmp_path: Path) -> None:
    db_path = seed_baseline(tmp_path)
    write_suite(tmp_path, expected="dog")

    result = invoke_compare(tmp_path, db_path)

    assert result.exit_code == 1, result.output
    assert "regressed" in result.output
    assert "1 regressed" in result.output


def test_compare_improvement_exits_zero(tmp_path: Path) -> None:
    db_path = seed_baseline(tmp_path, expected="dog")
    write_suite(tmp_path, expected="cat")

    result = invoke_compare(tmp_path, db_path)

    assert result.exit_code == 0, result.output
    assert "improved" in result.output


def test_compare_preexisting_failure_unchanged_exits_zero(tmp_path: Path) -> None:
    db_path = seed_baseline(tmp_path, expected="dog")

    result = invoke_compare(tmp_path, db_path)

    assert result.exit_code == 0, result.output
    assert "unchanged" in result.output
    assert "0 regressed" in result.output


def test_compare_warns_when_prompt_changed(tmp_path: Path) -> None:
    db_path = seed_baseline(tmp_path)
    write_suite(tmp_path, prompt="Please summarize this: {text}")

    result = invoke_compare(tmp_path, db_path)

    assert result.exit_code == 0, result.output
    assert "prompt has changed since baseline" in result.output


def test_compare_does_not_save_current_run(tmp_path: Path) -> None:
    db_path = seed_baseline(tmp_path)
    with ResultStore(db_path) as store:
        baseline = store.get_baseline_run("summarizer")
    assert baseline is not None

    write_suite(tmp_path, expected="dog")
    result = invoke_compare(tmp_path, db_path)
    assert result.exit_code == 1, result.output

    with ResultStore(db_path) as store:
        latest = store.get_latest_run("summarizer")
    assert latest is not None
    assert latest.id == baseline.id


def test_compare_provider_error_exits_three(tmp_path: Path) -> None:
    db_path = seed_baseline(tmp_path)
    write_suite(tmp_path, provider="nope/model")

    result = invoke_compare(tmp_path, db_path)

    assert result.exit_code == 3, result.output
    assert "Unknown provider" in result.output


def test_print_comparison_results_renders_rows_and_summary() -> None:
    comparison = SuiteComparison(
        suite_name="summarizer",
        baseline_run_id=3,
        comparisons=[
            CaseComparison(
                test_id="regressed",
                status="regressed",
                baseline_passed=True,
                current_passed=False,
                baseline_output="old",
                current_output="new",
            ),
            CaseComparison(
                test_id="gone",
                status="removed",
                baseline_passed=True,
                current_passed=None,
                baseline_output="old",
                current_output=None,
            ),
        ],
    )
    buffer = StringIO()

    print_comparison_results(comparison, console=Console(file=buffer, width=120))

    text = buffer.getvalue()
    assert "baseline run #3" in text
    assert "regressed" in text
    assert "removed" in text
    assert "1 regressed" in text
    assert "1 removed" in text
