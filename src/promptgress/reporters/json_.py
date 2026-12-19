"""JSON reporter: machine-readable rendering of a suite run.

Module is named ``json_`` (not ``json``) so it can never shadow the
stdlib ``json`` module on imports.
"""

import json
from typing import Any

from promptgress.compare import SuiteComparison
from promptgress.runner import SuiteRunResult

__all__ = [
    "comparison_to_dict",
    "render_comparison_json",
    "render_run_json",
    "run_to_dict",
]


def run_to_dict(run: SuiteRunResult) -> dict[str, Any]:
    """Convert a suite run into plain JSON-serializable data.

    Assertion entries carry type/passed/score/detail (the configured
    ``value``/schema are intentionally omitted: reports describe what
    happened, and config values are not guaranteed JSON-serializable
    for programmatically built assertions).
    """
    return {
        "suite_name": run.suite_name,
        "provider": run.provider,
        "prompt_hash": run.prompt_hash,
        "summary": {
            "total": run.total,
            "passed": run.passed_count,
            "failed": run.failed_count,
            "all_passed": run.all_passed,
            "total_latency_ms": sum(case.latency_ms for case in run.results),
            "total_cost": run.total_cost,
        },
        "results": [
            {
                "test_id": case.test_id,
                "output": case.output,
                "passed": case.passed,
                "latency_ms": case.latency_ms,
                "tokens_in": case.tokens_in,
                "tokens_out": case.tokens_out,
                "cost": case.cost,
                "cached": case.cached,
                "assertions": [
                    {
                        "type": config.type,
                        "passed": result.passed,
                        "score": result.score,
                        "detail": result.detail,
                    }
                    for config, result in case.assertion_results
                ],
            }
            for case in run.results
        ],
    }


def render_run_json(run: SuiteRunResult, *, indent: int = 2) -> str:
    """Render a suite run as a JSON string ending with a newline."""
    return json.dumps(run_to_dict(run), indent=indent, ensure_ascii=False) + "\n"


def comparison_to_dict(comparison: SuiteComparison) -> dict[str, Any]:
    """Convert a baseline comparison into plain JSON-serializable data."""
    return {
        "suite_name": comparison.suite_name,
        "baseline_run_id": comparison.baseline_run_id,
        "baseline_ref": comparison.baseline_ref,
        "summary": {
            "regressed": comparison.regressed_count,
            "improved": comparison.improved_count,
            "changed": comparison.changed_count,
            "unchanged": comparison.unchanged_count,
            "added": comparison.added_count,
            "removed": comparison.removed_count,
            "has_regressions": comparison.has_regressions,
        },
        "comparisons": [
            {
                "test_id": case.test_id,
                "status": case.status,
                "baseline_passed": case.baseline_passed,
                "current_passed": case.current_passed,
                "baseline_output": case.baseline_output,
                "current_output": case.current_output,
            }
            for case in comparison.comparisons
        ],
    }


def render_comparison_json(comparison: SuiteComparison, *, indent: int = 2) -> str:
    """Render a comparison as a JSON string ending with a newline."""
    data = comparison_to_dict(comparison)
    return json.dumps(data, indent=indent, ensure_ascii=False) + "\n"
