"""Tests for the HTML reporters (escaping + structure, offline)."""

from promptgress.assertions.base import AssertionResult
from promptgress.compare import CaseComparison, SuiteComparison
from promptgress.config import AssertionConfig
from promptgress.reporters.html import (
    render_comparison_html,
    render_run_html,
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


def test_run_html_document_structure_and_rows() -> None:
    html = render_run_html(make_run())

    assert html.startswith("<!DOCTYPE html>")
    assert html.endswith("\n")
    assert "<title>Suite run: summarizer</title>" in html
    assert "<style>" in html
    assert "<script" not in html.lower()
    assert "<li>Total: 2</li>" in html
    assert '<td class="pass">PASS</td>' in html
    assert '<td class="fail">FAIL</td>' in html
    assert "<td>1.5</td>" in html


def test_run_html_lists_only_failed_details() -> None:
    html = render_run_html(make_run())

    assert "<h2>Failure details</h2>" in html
    assert "<h3>has-dog</h3>" in html
    assert "contains: output does not contain &#x27;dog&#x27;" in html
    assert "output contains" not in html


def test_run_html_escapes_untrusted_text() -> None:
    run = SuiteRunResult(
        suite_name="<script>alert(1)</script>",
        provider="mock/echo",
        results=[
            CaseResult(
                test_id="<b>evil</b>",
                output="<script>alert(2)</script>",
                passed=False,
                assertion_results=[
                    (
                        AssertionConfig(type="contains", value="x"),
                        AssertionResult(passed=False, detail='<b>bad</b> & "quoted"'),
                    )
                ],
                latency_ms=0.0,
            )
        ],
    )

    html = render_run_html(run)

    assert "<script>alert" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;b&gt;evil&lt;/b&gt;" in html
    assert "&lt;b&gt;bad&lt;/b&gt; &amp; &quot;quoted&quot;" in html


def test_comparison_html_rows_and_summary() -> None:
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

    html = render_comparison_html(comparison)

    assert "<title>Baseline comparison: summarizer</title>" in html
    assert "<p>Baseline run: #7</p>" in html
    assert "<li>Regressed: 1</li>" in html
    assert '<td class="status-regressed">regressed</td>' in html
    assert "<td>-</td>" in html  # missing baseline side for 'added'
