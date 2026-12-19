"""Terminal reporter: Rich tables for runs and baseline comparisons."""

from rich.console import Console
from rich.table import Table

from promptgress.compare import ComparisonStatus, SuiteComparison
from promptgress.runner import SuiteRunResult, TestCaseResult


def _failed_details(result: TestCaseResult) -> str:
    """One 'type: detail' line per failed assertion ('' when none failed)."""
    lines = [
        f"{config.type}: {assertion_result.detail}"
        for config, assertion_result in result.assertion_results
        if not assertion_result.passed
    ]
    return "\n".join(lines)


def print_run_results(run: SuiteRunResult, console: Console | None = None) -> None:
    """Print a run's results as a table followed by a summary line.

    Args:
        run: The finished suite run to display.
        console: Rich console to print to; a default stdout console is
            created when omitted. Tests inject a buffer-backed console
            so the rendered text can be asserted deterministically.
    """
    console = console or Console()

    table = Table(title=f"{run.suite_name} ({run.provider})")
    table.add_column("Test")
    table.add_column("Status")
    table.add_column("Details")

    for result in run.results:
        status = "[green]PASS[/green]" if result.passed else "[red]FAIL[/red]"
        details = _failed_details(result) or "-"
        table.add_row(result.test_id, status, details)

    console.print(table)
    console.print(
        f"\nSummary: {run.passed_count}/{run.total} passed, {run.failed_count} failed"
    )


_STATUS_STYLES: dict[ComparisonStatus, str] = {
    "regressed": "red",
    "improved": "green",
    "changed": "yellow",
    "unchanged": "dim",
    "added": "cyan",
    "removed": "magenta",
}


def _pass_fail(passed: bool | None) -> str:
    if passed is None:
        return "-"
    return "[green]PASS[/green]" if passed else "[red]FAIL[/red]"


def print_comparison_results(
    comparison: SuiteComparison, console: Console | None = None
) -> None:
    """Print a baseline comparison table followed by a counts summary.

    Args:
        comparison: Per-case diffs produced by ``compare_runs``.
        console: Rich console to print to (stdout by default); tests
            inject a buffer-backed console for deterministic output.
    """
    console = console or Console()

    baseline_label = (
        f"baseline {comparison.baseline_ref}"
        if comparison.baseline_ref is not None
        else f"baseline run #{comparison.baseline_run_id}"
    )
    table = Table(title=f"{comparison.suite_name} vs {baseline_label}")
    table.add_column("Test")
    table.add_column("Baseline")
    table.add_column("Current")
    table.add_column("Status")

    for case in comparison.comparisons:
        style = _STATUS_STYLES[case.status]
        table.add_row(
            case.test_id,
            _pass_fail(case.baseline_passed),
            _pass_fail(case.current_passed),
            f"[{style}]{case.status}[/{style}]",
        )

    console.print(table)
    console.print(
        f"\nSummary: {comparison.regressed_count} regressed, "
        f"{comparison.improved_count} improved, "
        f"{comparison.changed_count} changed, "
        f"{comparison.unchanged_count} unchanged, "
        f"{comparison.added_count} added, "
        f"{comparison.removed_count} removed"
    )
