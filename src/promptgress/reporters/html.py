"""HTML reporters: standalone, self-contained report documents.

No external assets and no JavaScript: one file with inline CSS that
is safe to open anywhere. Every piece of user-controlled text (suite
names, test ids, model outputs in details) passes through
``html.escape`` — reports must never become an XSS vector when shared.
"""

from html import escape

from promptgress.compare import ComparisonStatus, SuiteComparison
from promptgress.runner import SuiteRunResult

__all__ = ["render_comparison_html", "render_run_html"]

_CSS = """
body { font-family: system-ui, sans-serif; margin: 2rem; color: #111; }
table { border-collapse: collapse; margin: 1rem 0; }
th, td { border: 1px solid #999; padding: 0.3rem 0.7rem; text-align: left; }
.pass, .status-improved, .status-unchanged { color: #067d17; }
.fail, .status-regressed { color: #b00020; }
.status-changed { color: #9a6700; }
.status-added { color: #0969da; }
.status-removed { color: #8250df; }
""".strip()

_KNOWN_STATUSES: frozenset[ComparisonStatus] = frozenset(
    {"regressed", "improved", "changed", "unchanged", "added", "removed"}
)


def _document(title: str, body_lines: list[str]) -> str:
    lines = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{escape(title)}</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        *body_lines,
        "</body>",
        "</html>",
    ]
    return "\n".join(lines) + "\n"


def _format_cost(cost: float | None) -> str:
    return "unknown" if cost is None else f"${cost:.4f}"


def _pass_fail_cell(passed: bool | None) -> str:
    """Return a complete PASS/FAIL (or plain '-') table cell."""
    if passed is None:
        return "<td>-</td>"
    css_class, label = ("pass", "PASS") if passed else ("fail", "FAIL")
    return f'<td class="{css_class}">{label}</td>'


def render_run_html(run: SuiteRunResult) -> str:
    """Render a suite run as a standalone HTML document."""
    body: list[str] = [
        f"<h1>Suite run: {escape(run.suite_name)}</h1>",
        f"<p>Provider: {escape(run.provider)}</p>",
        f"<p>Prompt hash: {escape(run.prompt_hash or '-')}</p>",
        "<h2>Summary</h2>",
        "<ul>",
        f"<li>Total: {run.total}</li>",
        f"<li>Passed: {run.passed_count}</li>",
        f"<li>Failed: {run.failed_count}</li>",
        f"<li>All passed: {'yes' if run.all_passed else 'no'}</li>",
        f"<li>Total latency: {sum(c.latency_ms for c in run.results):.1f} ms</li>",
        f"<li>Total cost: {_format_cost(run.total_cost)}</li>",
        "</ul>",
        "<h2>Results</h2>",
        "<table>",
        (
            "<thead><tr><th>Test</th><th>Status</th><th>Latency (ms)</th>"
            "<th>Tokens in</th><th>Tokens out</th><th>Cached</th></tr></thead>"
        ),
        "<tbody>",
    ]

    for case in run.results:
        tokens_in = "-" if case.tokens_in is None else str(case.tokens_in)
        tokens_out = "-" if case.tokens_out is None else str(case.tokens_out)
        body.append(
            f"<tr><td>{escape(case.test_id)}</td>"
            f"{_pass_fail_cell(case.passed)}"
            f"<td>{case.latency_ms:.1f}</td>"
            f"<td>{tokens_in}</td><td>{tokens_out}</td>"
            f"<td>{'yes' if case.cached else 'no'}</td></tr>"
        )
    body.append("</tbody></table>")

    failed_cases = [case for case in run.results if not case.passed]
    if failed_cases:
        body.extend(["<h2>Failure details</h2>"])
        for case in failed_cases:
            body.append(f"<h3>{escape(case.test_id)}</h3>")
            body.append("<ul>")
            for config, result in case.assertion_results:
                if not result.passed:
                    body.append(
                        f"<li>{escape(config.type)}: {escape(result.detail)}</li>"
                    )
            body.append("</ul>")

    return _document(f"Suite run: {run.suite_name}", body)


def render_comparison_html(comparison: SuiteComparison) -> str:
    """Render a baseline comparison as a standalone HTML document."""
    body: list[str] = [
        f"<h1>Baseline comparison: {escape(comparison.suite_name)}</h1>",
        (
            f"<p>Baseline ref: {escape(comparison.baseline_ref)}</p>"
            if comparison.baseline_ref is not None
            else f"<p>Baseline run: #{comparison.baseline_run_id}</p>"
        ),
        "<h2>Summary</h2>",
        "<ul>",
        f"<li>Regressed: {comparison.regressed_count}</li>",
        f"<li>Improved: {comparison.improved_count}</li>",
        f"<li>Changed: {comparison.changed_count}</li>",
        f"<li>Unchanged: {comparison.unchanged_count}</li>",
        f"<li>Added: {comparison.added_count}</li>",
        f"<li>Removed: {comparison.removed_count}</li>",
        (f"<li>Has regressions: {'yes' if comparison.has_regressions else 'no'}</li>"),
        "</ul>",
        "<h2>Results</h2>",
        "<table>",
        (
            "<thead><tr><th>Test</th><th>Baseline</th><th>Current</th>"
            "<th>Status</th></tr></thead>"
        ),
        "<tbody>",
    ]

    for case in comparison.comparisons:
        # Status is a Literal type, but sanitise before using it in a
        # class attribute anyway: defence in depth costs one lookup.
        status_class = (
            f"status-{case.status}" if case.status in _KNOWN_STATUSES else "status"
        )
        body.append(
            f"<tr><td>{escape(case.test_id)}</td>"
            f"{_pass_fail_cell(case.baseline_passed)}"
            f"{_pass_fail_cell(case.current_passed)}"
            f'<td class="{status_class}">{escape(case.status)}</td></tr>'
        )
    body.append("</tbody></table>")

    title = f"Baseline comparison: {comparison.suite_name}"
    return _document(title, body)
