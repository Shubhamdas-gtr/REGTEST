"""Tests for `compare --against <ref>` against a real temp git repo."""

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from promptgress.cli import app
from promptgress.compare import CaseComparison, SuiteComparison
from promptgress.reporters.json_ import comparison_to_dict
from promptgress.reporters.markdown import render_comparison_markdown
from promptgress.reporters.terminal import print_comparison_results
from promptgress.runner import SuiteRunResult
from promptgress.runner import TestCaseResult as CaseResult
from promptgress.store import suite_run_to_stored_run

runner = CliRunner()


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def suite_yaml(prompt_line: str, expected: str) -> str:
    return f"""\
name: summarizer
provider: mock/echo
{prompt_line}
tests:
  - id: has-cat
    vars:
      text: "The cat sat."
    assert:
      - type: contains
        value: "{expected}"
"""


@pytest.fixture(scope="module")
def repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp_path = tmp_path_factory.mktemp("repo")
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "Tester")
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "prompt.txt").write_text("Summarize: {text}", encoding="utf-8")
    (prompts / "suite.yaml").write_text(
        suite_yaml("prompt_file: prompt.txt", "cat"), encoding="utf-8"
    )
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "v1 passing")
    git(tmp_path, "tag", "v1")

    # v2 (current HEAD): prompt wording and assertion changed -> regressed.
    (prompts / "prompt.txt").write_text("Please summarize: {text}", encoding="utf-8")
    (prompts / "suite.yaml").write_text(
        suite_yaml("prompt_file: prompt.txt", "dog"), encoding="utf-8"
    )
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "v2 regressed")
    return tmp_path


def invoke_compare(repo: Path, tmp_path: Path, ref: str):
    return runner.invoke(
        app,
        [
            "compare",
            str(repo / "prompts" / "suite.yaml"),
            "--against",
            ref,
            "--db-path",
            str(tmp_path / "unused.db"),
        ],
    )


def test_compare_against_tag_detects_regression(repo: Path, tmp_path: Path) -> None:
    result = invoke_compare(repo, tmp_path, "v1")

    assert result.exit_code == 1, result.output
    assert "vs baseline v1" in result.output
    assert "regressed" in result.output
    assert "prompt has changed since baseline" in result.output


def test_compare_against_head_is_unchanged(repo: Path, tmp_path: Path) -> None:
    result = invoke_compare(repo, tmp_path, "HEAD")

    assert result.exit_code == 0, result.output
    assert "unchanged" in result.output
    assert "prompt has changed" not in result.output


def test_compare_against_unknown_ref_exits_two(repo: Path, tmp_path: Path) -> None:
    result = invoke_compare(repo, tmp_path, "no-such-ref")

    assert result.exit_code == 2, result.output
    assert "no-such-ref" in result.output
    assert "Traceback" not in result.output


def test_compare_against_does_not_create_database(repo: Path, tmp_path: Path) -> None:
    result = invoke_compare(repo, tmp_path, "v1")

    assert result.exit_code == 1, result.output
    assert not (tmp_path / "unused.db").exists()


def test_baseline_ref_flows_through_reporters() -> None:
    comparison = SuiteComparison(
        suite_name="summarizer",
        baseline_run_id=0,
        comparisons=[
            CaseComparison(
                test_id="t",
                status="regressed",
                baseline_passed=True,
                current_passed=False,
                baseline_output="old",
                current_output="new",
            )
        ],
        baseline_ref="v1",
    )

    data = comparison_to_dict(comparison)
    assert data["baseline_ref"] == "v1"
    assert data["baseline_run_id"] == 0

    markdown = render_comparison_markdown(comparison)
    assert "- Baseline ref: v1" in markdown

    from io import StringIO

    from rich.console import Console

    buffer = StringIO()
    print_comparison_results(comparison, console=Console(file=buffer, width=120))
    assert "vs baseline v1" in buffer.getvalue()


def test_suite_run_to_stored_run_conversion() -> None:
    from promptgress.assertions.base import AssertionResult
    from promptgress.config import AssertionConfig

    run = SuiteRunResult(
        suite_name="summarizer",
        provider="mock/echo",
        prompt_hash="abc",
        results=[
            CaseResult(
                test_id="t",
                output="out",
                passed=True,
                assertion_results=[
                    (
                        AssertionConfig(type="contains", value="x"),
                        AssertionResult(passed=True, score=0.5, detail="ok"),
                    )
                ],
                latency_ms=1.0,
                tokens_in=3,
                tokens_out=2,
                cost=0.25,
            )
        ],
    )

    stored = suite_run_to_stored_run(run, git_ref="v1")

    assert stored.id == 0
    assert stored.git_ref == "v1"
    assert stored.provider == "mock"
    assert stored.model == "echo"
    assert stored.prompt_hash == "abc"
    assert stored.total_cost == 0.25
    assert stored.results[0].cost == 0.25
    assert stored.results[0].assertions[0].type == "contains"
    assert stored.results[0].assertions[0].score == 0.5
