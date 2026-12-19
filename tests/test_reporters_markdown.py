"""Tests for the Markdown reporters (deterministic, offline)."""

from promptgress.assertions.base import AssertionResult
from promptgress.compare import CaseComparison, SuiteComparison
from promptgress.config import AssertionConfig
from promptgress.reporters.markdown import (
    render_comparison_markdown,
    render_run_markdown,
)
from promptgress.runner import SuiteRunResult
from promptgress.runner import TestCaseResult as CaseResult


def make_run() -> SuiteRunResult:
    return SuiteRunResult(
        suite_name="summarizer",
        provider="mock/echo",
        prompt_hash="abc123",
        results=[
            CaseResult(
                test_id="has-cat",
                output="The cat sat.",
                passed=True,
                assertion_results=[
                    (
                        AssertionConfig(type="contains", value="cat"),
                        AssertionResult(passed=True, detail="output contains 'cat'"),
                    )
                ],
                latency_ms=1.5,
                tokens_in=10,
                tokens_out=3,
                cached=False,
            ),
            CaseResult(
                test_id="has-dog",
                output="The cat sat.",
                passed=False,
                assertion_results=[
                    (
                        AssertionConfig(type="contains", value="dog"),
                        AssertionResult(
                            passed=False, detail="output does not contain 'dog'"
                        ),
                    )
                ],
                latency_ms=2.5,
                tokens_in=10,
                tokens_out=None,
                cached=True,
            ),
        ],
    )


def test_run_markdown_has_title_summary_and_table() -> None:
    markdown = render_run_markdown(make_run())

    assert markdown.endswith("\n")
    assert "# Suite run: summarizer" in markdown
    assert "- Provider: mock/echo" in markdown
    assert "- Prompt hash: abc123" in markdown
    assert "## Summary" in markdown
    assert "- Total: 2" in markdown
    assert "- Passed: 1" in markdown
    assert "- Failed: 1" in markdown
    assert "- Total latency: 4.0 ms" in markdown
    assert "| has-cat | PASS | 1.5 | 10 | 3 | no |" in markdown
    assert "| has-dog | FAIL | 2.5 | 10 | - | yes |" in markdown


def test_run_markdown_lists_only_failed_assertion_details() -> None:
    markdown = render_run_markdown(make_run())

    assert "## Failure details" in markdown
    assert "### has-dog" in markdown
    assert "- contains: output does not contain 'dog'" in markdown
    assert "output contains 'cat'" not in markdown


def test_run_markdown_escapes_table_cells() -> None:
    run = SuiteRunResult(
        suite_name="s",
        provider="mock/echo",
        results=[
            CaseResult(
                test_id="a|b",
                output="x",
                passed=False,
                assertion_results=[
                    (
                        AssertionConfig(type="contains", value="x"),
                        AssertionResult(passed=False, detail="bad | thing\nnext line"),
                    )
                ],
                latency_ms=0.0,
            )
        ],
    )

    markdown = render_run_markdown(run)

    assert r"| a\|b | FAIL |" in markdown
    assert r"- contains: bad \| thing next line" in markdown


def test_comparison_markdown_has_table_and_counts() -> None:
    comparison = SuiteComparison(
        suite_name="summarizer",
        baseline_run_id=7,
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
                test_id="added",
                status="added",
                baseline_passed=None,
                current_passed=True,
                baseline_output=None,
                current_output="new",
            ),
        ],
    )

    markdown = render_comparison_markdown(comparison)

    assert markdown.endswith("\n")
    assert "# Baseline comparison: summarizer" in markdown
    assert "- Baseline run: #7" in markdown
    assert "- Regressed: 1" in markdown
    assert "- Added: 1" in markdown
    assert "- Has regressions: yes" in markdown
    assert "| regressed | PASS | FAIL | regressed |" in markdown
    assert "| added | - | PASS | added |" in markdown
