"""Terminal reporter: a Rich table of one suite run plus a summary line."""

from rich.console import Console
from rich.table import Table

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
