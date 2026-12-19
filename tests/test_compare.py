"""Tests for the run comparator (pure logic, no I/O)."""

import pytest

from promptgress.assertions.base import AssertionResult
from promptgress.compare import compare_runs
from promptgress.config import AssertionConfig
from promptgress.runner import SuiteRunResult
from promptgress.runner import TestCaseResult as CaseResult
from promptgress.store import StoredAssertionResult, StoredCaseResult, StoredRun


def current_case(
    test_id: str,
    passed: bool,
    output: str,
    score: float | None = None,
) -> CaseResult:
    assertion_type = "llm_judge" if score is not None else "contains"
    return CaseResult(
        test_id=test_id,
        output=output,
        passed=passed,
        assertion_results=[
            (
                AssertionConfig(type=assertion_type),
                AssertionResult(passed=passed, score=score),
            )
        ],
        latency_ms=0.0,
    )


def baseline_case(
    test_id: str,
    passed: bool,
    output: str,
    score: float | None = None,
) -> StoredCaseResult:
    assertion_type = "llm_judge" if score is not None else "contains"
    return StoredCaseResult(
        test_id=test_id,
        output=output,
        passed=passed,
        score=None,
        latency_ms=0.0,
        tokens_in=None,
        tokens_out=None,
        cached=False,
        assertions=[
            StoredAssertionResult(
                type=assertion_type, passed=passed, score=score, detail=""
            )
        ],
    )


def make_baseline(cases: list[StoredCaseResult]) -> StoredRun:
    return StoredRun(
        id=7,
        suite_name="summarizer",
        prompt_hash="h",
        provider="mock",
        model="echo",
        git_ref=None,
        is_baseline=True,
        created_at="2026-01-01T00:00:00+00:00",
        total_cost=None,
        total_latency_ms=0.0,
        results=cases,
    )


def test_compare_classifies_every_status() -> None:
    baseline = make_baseline(
        [
            baseline_case("regressed", True, "was good"),
            baseline_case("improved", False, "was bad"),
            baseline_case("changed-output", True, "old answer"),
            baseline_case("still-failing", False, "old failure"),
            baseline_case("unchanged", True, "same answer"),
            baseline_case("changed-score", True, "same answer", score=0.9),
            baseline_case("removed", True, "gone"),
        ]
    )
    current = SuiteRunResult(
        suite_name="summarizer",
        provider="mock/echo",
        results=[
            current_case("regressed", False, "now bad"),
            current_case("improved", True, "now good"),
            current_case("changed-output", True, "new answer"),
            current_case("still-failing", False, "new failure"),
            current_case("unchanged", True, "same answer"),
            current_case("changed-score", True, "same answer", score=0.4),
            current_case("added", True, "brand new"),
        ],
    )

    comparison = compare_runs(current, baseline)

    assert comparison.baseline_run_id == 7
    assert [(c.test_id, c.status) for c in comparison.comparisons] == [
        ("regressed", "regressed"),
        ("improved", "improved"),
        ("changed-output", "changed"),
        ("still-failing", "changed"),
        ("unchanged", "unchanged"),
        ("changed-score", "changed"),
        ("added", "added"),
        ("removed", "removed"),
    ]
    assert comparison.regressed_count == 1
    assert comparison.improved_count == 1
    assert comparison.changed_count == 3
    assert comparison.unchanged_count == 1
    assert comparison.added_count == 1
    assert comparison.removed_count == 1
    assert comparison.has_regressions is True


def test_removed_case_carries_baseline_side_only() -> None:
    baseline = make_baseline([baseline_case("gone", True, "old output")])
    current = SuiteRunResult(suite_name="summarizer", provider="mock/echo", results=[])

    comparison = compare_runs(current, baseline)

    case = comparison.comparisons[0]
    assert case.status == "removed"
    assert case.baseline_passed is True
    assert case.current_passed is None
    assert case.baseline_output == "old output"
    assert case.current_output is None
    assert comparison.has_regressions is False


def test_no_regressions_when_nothing_worsened() -> None:
    baseline = make_baseline([baseline_case("a", False, "bad")])
    current = SuiteRunResult(
        suite_name="summarizer",
        provider="mock/echo",
        results=[current_case("a", True, "good")],
    )

    comparison = compare_runs(current, baseline)

    assert comparison.has_regressions is False
    assert comparison.improved_count == 1


def test_suite_name_mismatch_rejected() -> None:
    baseline = make_baseline([])
    current = SuiteRunResult(suite_name="other-suite", provider="mock/echo", results=[])

    with pytest.raises(ValueError, match="different suites"):
        compare_runs(current, baseline)
