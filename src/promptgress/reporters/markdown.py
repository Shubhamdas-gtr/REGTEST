"""Markdown reporters: human-readable run/comparison reports.

Suitable for committing as artifacts or pasting into issues/PRs.
User-controlled text (ids, outputs, details) is escaped for tables
(``|`` -> ``\\|``, backslashes doubled, newlines flattened) so model
output can never corrupt the Markdown structure.
"""

from promptgress.compare import SuiteComparison
from promptgress.runner import SuiteRunResult

__all__ = ["render_comparison_markdown", "render_run_markdown"]


def _cell(value: object) -> str:
    """Escape a value for safe use inside a Markdown table cell/line."""
    text = str(value).replace("\\", "\\\\")
    text = text.replace("|", "\\|")
    return text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


def _format_cost(cost: float | None) -> str:
    return "unknown" if cost is None else f"${cost:.4f}"


def _pass_fail(passed: bool | None) -> str:
    if passed is None:
        return "-"
    return "PASS" if passed else "FAIL"


def render_run_markdown(run: SuiteRunResult) -> str:
    """Render a suite run as Markdown, ending with a newline."""
    lines: list[str] = [
        f"# Suite run: {_cell(run.suite_name)}",
        "",
        f"- Provider: {_cell(run.provider)}",
        f"- Prompt hash: {run.prompt_hash or '-'}",
        "",
        "## Summary",
        "",
        f"- Total: {run.total}",
        f"- Passed: {run.passed_count}",
        f"- Failed: {run.failed_count}",
        f"- All passed: {'yes' if run.all_passed else 'no'}",
        f"- Total latency: {sum(case.latency_ms for case in run.results):.1f} ms",
        f"- Total cost: {_format_cost(run.total_cost)}",
        "",
        "## Results",
        "",
        "| Test | Status | Latency (ms) | Tokens in | Tokens out | Cached |",
        "|---|---|---|---|---|---|",
    ]

    for case in run.results:
        tokens_in = "-" if case.tokens_in is None else str(case.tokens_in)
        tokens_out = "-" if case.tokens_out is None else str(case.tokens_out)
        lines.append(
            f"| {_cell(case.test_id)} | {_pass_fail(case.passed)} "
            f"| {case.latency_ms:.1f} | {tokens_in} | {tokens_out} "
            f"| {'yes' if case.cached else 'no'} |"
        )

    failed_cases = [case for case in run.results if not case.passed]
    if failed_cases:
        lines.extend(["", "## Failure details"])
        for case in failed_cases:
            lines.extend(["", f"### {_cell(case.test_id)}", ""])
            for config, result in case.assertion_results:
                if not result.passed:
                    lines.append(f"- {_cell(config.type)}: {_cell(result.detail)}")

    return "\n".join(lines) + "\n"


def render_comparison_markdown(comparison: SuiteComparison) -> str:
    """Render a baseline comparison as Markdown, ending with a newline."""
    lines: list[str] = [
        f"# Baseline comparison: {_cell(comparison.suite_name)}",
        "",
        (
            f"- Baseline ref: {_cell(comparison.baseline_ref)}"
            if comparison.baseline_ref is not None
            else f"- Baseline run: #{comparison.baseline_run_id}"
        ),
        "",
        "## Summary",
        "",
        f"- Regressed: {comparison.regressed_count}",
        f"- Improved: {comparison.improved_count}",
        f"- Changed: {comparison.changed_count}",
        f"- Unchanged: {comparison.unchanged_count}",
        f"- Added: {comparison.added_count}",
        f"- Removed: {comparison.removed_count}",
        f"- Has regressions: {'yes' if comparison.has_regressions else 'no'}",
        "",
        "## Results",
        "",
        "| Test | Baseline | Current | Status |",
        "|---|---|---|---|",
    ]

    for case in comparison.comparisons:
        lines.append(
            f"| {_cell(case.test_id)} | {_pass_fail(case.baseline_passed)} "
            f"| {_pass_fail(case.current_passed)} | {_cell(case.status)} |"
        )

    return "\n".join(lines) + "\n"
