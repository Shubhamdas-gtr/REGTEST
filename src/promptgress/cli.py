"""REGTEST command-line interface (Typer).

Exit codes (AGENTS.md section 3):
    0 = all assertions passed
    1 = assertion failures
    2 = suite config / usage errors (SuiteError, RunnerError)
    3 = provider/runtime errors (ProviderError)

Expected errors are printed as friendly messages, never tracebacks.
"""

import asyncio
import sqlite3
from pathlib import Path
from typing import Annotated

import typer

from promptgress.cache import ResponseCache
from promptgress.compare import compare_runs
from promptgress.config import SuiteConfig, SuiteError, load_suite
from promptgress.providers.base import ProviderError
from promptgress.providers.registry import available_providers
from promptgress.reporters.terminal import (
    print_comparison_results,
    print_run_results,
)
from promptgress.runner import RunnerError, SuiteRunResult, run_suite
from promptgress.store import ResultStore

app = typer.Typer(help="REGTEST: git-aware prompt regression testing for Python teams.")


def _run_loaded_suite(
    suite: SuiteConfig,
    suite_path: Path,
    max_concurrency: int,
    *,
    cache: ResponseCache | None = None,
) -> tuple[SuiteRunResult | None, int]:
    """Run an already-loaded suite; return (result, 0) or (None, exit code)."""
    try:
        result = asyncio.run(
            run_suite(
                suite,
                suite_dir=suite_path.parent,
                max_concurrency=max_concurrency,
                cache=cache,
            )
        )
    except RunnerError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return None, 2
    except ProviderError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return None, 3
    return result, 0


def _execute_run(
    suite_path: Path,
    max_concurrency: int,
    *,
    db_path: Path,
    save_baseline: bool,
) -> int:
    """Load and run one suite file, persist it, return the exit code.

    Kept separate from the Typer command so the exit-code mapping can
    be unit-tested directly, without CLI parsing in the way. Every
    completed run is saved; ``save_baseline`` also marks it as the
    suite's baseline. Runs that fail to execute save nothing.
    """
    try:
        suite = load_suite(suite_path)
    except SuiteError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return 2

    try:
        with ResultStore(db_path) as store:
            result, exit_code = _run_loaded_suite(
                suite,
                suite_path,
                max_concurrency,
                cache=ResponseCache(store),
            )
            if result is None:
                return exit_code
            run_id = store.save_run(result, is_baseline=save_baseline)
    except (OSError, sqlite3.Error) as exc:
        typer.echo(f"Error: Failed to save run to {db_path}: {exc}", err=True)
        return 3

    print_run_results(result)
    saved = f"Saved run {run_id} to {db_path}"
    typer.echo(saved + (" as baseline." if save_baseline else "."))
    return 0 if result.all_passed else 1


def _execute_compare(
    suite_path: Path,
    max_concurrency: int,
    *,
    db_path: Path,
) -> int:
    """Run a suite and diff it against its stored baseline.

    Read-only with respect to the store: the current run is compared
    but not saved (use ``run`` / ``run --save-baseline`` to record runs).

    Exit codes: 1 iff at least one case regressed, else 0; 2 for
    config/no-baseline errors; 3 for provider/runtime errors. A
    pre-existing failure that is unchanged from baseline does not
    block a compare — that is what ``regtest run`` exit 1 is for.
    """
    try:
        suite = load_suite(suite_path)
    except SuiteError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return 2

    if not db_path.is_file():
        typer.echo(
            f"Error: No baseline found for suite {suite.name!r} "
            f"(no database at {db_path}). Run with --save-baseline first.",
            err=True,
        )
        return 2

    try:
        with ResultStore(db_path) as store:
            baseline = store.get_baseline_run(suite.name)
    except (OSError, sqlite3.Error) as exc:
        typer.echo(f"Error: Failed to read baseline from {db_path}: {exc}", err=True)
        return 3

    if baseline is None:
        typer.echo(
            f"Error: No baseline found for suite {suite.name!r} in {db_path}. "
            "Run 'regtest run ... --save-baseline' first.",
            err=True,
        )
        return 2

    current, exit_code = _run_loaded_suite(suite, suite_path, max_concurrency)
    if current is None:
        return exit_code

    if current.prompt_hash != baseline.prompt_hash:
        typer.echo(
            f"Warning: prompt has changed since baseline (run #{baseline.id}).",
            err=True,
        )

    comparison = compare_runs(current, baseline)
    print_comparison_results(comparison)
    return 1 if comparison.has_regressions else 0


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
    db_path: Annotated[
        Path,
        typer.Option(
            "--db-path",
            help="Where to store runs (default: .regtest/regtest.db).",
        ),
    ] = Path(".regtest/regtest.db"),
    save_baseline: Annotated[
        bool,
        typer.Option(
            "--save-baseline",
            help="Mark this run as the suite's baseline for later comparison.",
        ),
    ] = False,
) -> None:
    """Run a suite: execute its prompt cases and report pass/fail."""
    raise typer.Exit(
        _execute_run(
            suite_path,
            max_concurrency,
            db_path=db_path,
            save_baseline=save_baseline,
        )
    )


@app.command()
def compare(
    suite_path: Annotated[
        Path, typer.Argument(help="Path to the suite YAML file to compare.")
    ],
    max_concurrency: Annotated[
        int,
        typer.Option(
            "--max-concurrency",
            help="Maximum number of test cases to run at the same time.",
        ),
    ] = 5,
    db_path: Annotated[
        Path,
        typer.Option(
            "--db-path",
            help="Where runs/baselines are stored (default: .regtest/regtest.db).",
        ),
    ] = Path(".regtest/regtest.db"),
) -> None:
    """Run a suite and diff it against its saved baseline."""
    raise typer.Exit(
        _execute_compare(
            suite_path,
            max_concurrency,
            db_path=db_path,
        )
    )


@app.command()
def providers() -> None:
    """List the provider names available to suites."""
    typer.echo("Available providers:")
    for name in available_providers():
        typer.echo(f"  - {name}")


if __name__ == "__main__":  # pragma: no cover
    app()
