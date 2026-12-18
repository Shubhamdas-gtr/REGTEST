"""REGTEST command-line interface (Typer).

Exit codes (AGENTS.md section 3):
    0 = all assertions passed
    1 = assertion failures
    2 = suite config / usage errors (SuiteError, RunnerError)
    3 = provider/runtime errors (ProviderError)

Expected errors are printed as friendly messages, never tracebacks.
"""

import asyncio
from pathlib import Path
from typing import Annotated

import typer

from promptgress.config import SuiteError, load_suite
from promptgress.providers.base import ProviderError
from promptgress.providers.registry import available_providers
from promptgress.reporters.terminal import print_run_results
from promptgress.runner import RunnerError, run_suite

app = typer.Typer(help="REGTEST: git-aware prompt regression testing for Python teams.")


def _execute_run(suite_path: Path, max_concurrency: int) -> int:
    """Load and run one suite file; return the process exit code.

    Kept separate from the Typer command so the exit-code mapping can
    be unit-tested directly, without CLI parsing in the way.
    """
    try:
        suite = load_suite(suite_path)
    except SuiteError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return 2

    try:
        result = asyncio.run(
            run_suite(
                suite,
                suite_dir=suite_path.parent,
                max_concurrency=max_concurrency,
            )
        )
    except RunnerError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return 2
    except ProviderError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return 3

    print_run_results(result)
    return 0 if result.all_passed else 1


@app.command()
def run(
    suite_path: Annotated[
        Path, typer.Argument(help="Path to the suite YAML file to run.")
    ],
    max_concurrency: Annotated[
        int,
        typer.Option(
            "--max-concurrency",
            help="Maximum number of test cases to run at the same time.",
        ),
    ] = 5,
) -> None:
    """Run a suite: execute its prompt cases and report pass/fail."""
    raise typer.Exit(_execute_run(suite_path, max_concurrency))


@app.command()
def providers() -> None:
    """List the provider names available to suites."""
    typer.echo("Available providers:")
    for name in available_providers():
        typer.echo(f"  - {name}")


if __name__ == "__main__":  # pragma: no cover
    app()
