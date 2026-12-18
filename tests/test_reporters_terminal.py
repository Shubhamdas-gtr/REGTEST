"""Tests for the Rich terminal reporter (injected console, offline)."""

from io import StringIO

from rich.console import Console

from promptgress.assertions.base import AssertionResult
from promptgress.config import AssertionConfig
from promptgress.reporters.terminal import print_run_results
from promptgress.runner import SuiteRunResult
from promptgress.runner import TestCaseResult as CaseResult


def make_run() -> SuiteRunResult:
    contains_cat = AssertionConfig(type="contains", value="cat")
    contains_dog = AssertionConfig(type="contains", value="dog")
    return SuiteRunResult(
        suite_name="summarizer",
        provider="mock/echo",
        results=[
            CaseResult(
                test_id="has-cat",
                output="The cat sat.",
                passed=True,
                assertion_results=[
                    (
                        contains_cat,
                        AssertionResult(passed=True, detail="output contains 'cat'"),
                    )
                ],
                latency_ms=0.0,
            ),
            CaseResult(
                test_id="has-dog",
                output="The cat sat.",
                passed=False,
                assertion_results=[
                    (
                        contains_cat,
                        AssertionResult(passed=True, detail="output contains 'cat'"),
                    ),
                    (
                        contains_dog,
                        AssertionResult(
                            passed=False, detail="output does not contain 'dog'"
                        ),
                    ),
                ],
                latency_ms=0.0,
            ),
        ],
    )


def render(run: SuiteRunResult) -> str:
    buffer = StringIO()
    print_run_results(run, console=Console(file=buffer, width=120))
    return buffer.getvalue()


def test_table_shows_title_statuses_and_summary() -> None:
    text = render(make_run())

    assert "summarizer" in text
    assert "mock/echo" in text
    assert "has-cat" in text
    assert "has-dog" in text
    assert text.index("has-cat") < text.index("has-dog")
    assert "PASS" in text
    assert "FAIL" in text
    assert "1/2 passed" in text
    assert "1 failed" in text


def test_only_failed_assertion_details_are_shown() -> None:
    text = render(make_run())

    assert "output does not contain 'dog'" in text
    assert "contains" in text
    # The passing assertion's detail is not repeated in the table.
    assert "output contains 'cat'" not in text


def test_all_passed_summary() -> None:
    all_passed = SuiteRunResult(
        suite_name="summarizer",
        provider="mock/echo",
        results=[
            CaseResult(
                test_id="has-cat",
                output="The cat sat.",
                passed=True,
                assertion_results=[],
                latency_ms=0.0,
            )
        ],
    )

    text = render(all_passed)

    assert "FAIL" not in text
    assert "1/1 passed" in text
    assert "0 failed" in text
