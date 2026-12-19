"""Tests for the JSON run reporter (deterministic, offline)."""

import json

from promptgress.assertions.base import AssertionResult
from promptgress.compare import CaseComparison, SuiteComparison
from promptgress.config import AssertionConfig
from promptgress.reporters.json_ import (
    comparison_to_dict,
    render_comparison_json,
    render_run_json,
    run_to_dict,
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
                output="héllo cat",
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
                cost=0.5,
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
                            passed=False,
                            score=0.0,
                            detail="output does not contain 'dog'",
                        ),
                    )
                ],
                latency_ms=2.5,
                tokens_in=10,
                tokens_out=None,
                cost=0.25,
                cached=True,
            ),
        ],
    )


def test_run_to_dict_structure() -> None:
    assert run_to_dict(make_run()) == {
        "suite_name": "summarizer",
        "provider": "mock/echo",
        "prompt_hash": "abc123",
        "summary": {
            "total": 2,
            "passed": 2 - 1,
            "failed": 1,
            "all_passed": False,
            "total_latency_ms": 4.0,
            "total_cost": 0.75,
        },
        "results": [
            {
                "test_id": "has-cat",
                "output": "héllo cat",
                "passed": True,
                "latency_ms": 1.5,
                "tokens_in": 10,
                "tokens_out": 3,
                "cost": 0.5,
                "cached": False,
                "assertions": [
                    {
                        "type": "contains",
                        "passed": True,
                        "score": None,
                        "detail": "output contains 'cat'",
                    }
                ],
            },
            {
                "test_id": "has-dog",
                "output": "The cat sat.",
                "passed": False,
                "latency_ms": 2.5,
                "tokens_in": 10,
                "tokens_out": None,
                "cost": 0.25,
                "cached": True,
                "assertions": [
                    {
                        "type": "contains",
                        "passed": False,
                        "score": 0.0,
                        "detail": "output does not contain 'dog'",
                    }
                ],
            },
        ],
    }


def test_render_run_json_round_trips_and_preserves_unicode() -> None:
    run = make_run()

    rendered = render_run_json(run)

    assert rendered.endswith("\n")
    assert "héllo" in rendered  # ensure_ascii=False: no \uXXXX escapes
    assert json.loads(rendered) == run_to_dict(run)


def test_empty_run_renders_zero_summary() -> None:
    empty = SuiteRunResult(suite_name="empty", provider="mock/echo", results=[])

    data = run_to_dict(empty)

    assert data["summary"] == {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "all_passed": True,
        "total_latency_ms": 0.0,
        "total_cost": 0.0,
    }
    assert data["results"] == []
    assert data["prompt_hash"] == ""


def make_comparison() -> SuiteComparison:
    return SuiteComparison(
        suite_name="summarizer",
        baseline_run_id=7,
        comparisons=[
            CaseComparison(
                test_id="regressed",
                status="regressed",
                baseline_passed=True,
                current_passed=False,
                baseline_output="héllo old",
                current_output="new",
            ),
            CaseComparison(
                test_id="added",
                status="added",
                baseline_passed=None,
                current_passed=True,
                baseline_output=None,
                current_output="brand new",
            ),
            CaseComparison(
                test_id="gone",
                status="removed",
                baseline_passed=False,
                current_passed=None,
                baseline_output="old",
                current_output=None,
            ),
        ],
    )


def test_comparison_to_dict_structure() -> None:
    assert comparison_to_dict(make_comparison()) == {
        "suite_name": "summarizer",
        "baseline_run_id": 7,
        "baseline_ref": None,
        "summary": {
            "regressed": 1,
            "improved": 0,
            "changed": 0,
            "unchanged": 0,
            "added": 1,
            "removed": 1,
            "has_regressions": True,
        },
        "comparisons": [
            {
                "test_id": "regressed",
                "status": "regressed",
                "baseline_passed": True,
                "current_passed": False,
                "baseline_output": "héllo old",
                "current_output": "new",
            },
            {
                "test_id": "added",
                "status": "added",
                "baseline_passed": None,
                "current_passed": True,
                "baseline_output": None,
                "current_output": "brand new",
            },
            {
                "test_id": "gone",
                "status": "removed",
                "baseline_passed": False,
                "current_passed": None,
                "baseline_output": "old",
                "current_output": None,
            },
        ],
    }


def test_render_comparison_json_round_trips() -> None:
    comparison = make_comparison()

    rendered = render_comparison_json(comparison)

    assert rendered.endswith("\n")
    assert "héllo" in rendered
    assert json.loads(rendered) == comparison_to_dict(comparison)


def test_empty_comparison_renders_zero_summary() -> None:
    empty = SuiteComparison(suite_name="s", baseline_run_id=1, comparisons=[])

    data = comparison_to_dict(empty)

    assert data["summary"] == {
        "regressed": 0,
        "improved": 0,
        "changed": 0,
        "unchanged": 0,
        "added": 0,
        "removed": 0,
        "has_regressions": False,
    }
    assert data["comparisons"] == []
