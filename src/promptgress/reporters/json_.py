"""JSON reporter: machine-readable rendering of a suite run.

Module is named ``json_`` (not ``json``) so it can never shadow the
stdlib ``json`` module on imports.
"""

import json
from typing import Any

from promptgress.runner import SuiteRunResult

__all__ = ["render_run_json", "run_to_dict"]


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
        },
        "results": [
            {
                "test_id": case.test_id,
                "output": case.output,
                "passed": case.passed,
                "latency_ms": case.latency_ms,
                "tokens_in": case.tokens_in,
                "tokens_out": case.tokens_out,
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
