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
from enum import Enum
from pathlib import Path
from typing import Annotated

import typer

from promptgress.cache import ResponseCache
from promptgress.compare import compare_runs
from promptgress.config import SuiteConfig, SuiteError, load_suite
from promptgress.gitutil import GitError, find_repo_root, load_suite_at_ref
from promptgress.providers.base import ProviderError
from promptgress.providers.registry import available_providers
from promptgress.reporters.html import render_comparison_html, render_run_html
from promptgress.reporters.json_ import render_comparison_json, render_run_json
from promptgress.reporters.markdown import (
    render_comparison_markdown,
    render_run_markdown,
)
from promptgress.reporters.terminal import (
    print_comparison_results,
    print_run_results,
)
from promptgress.runner import RunnerError, SuiteRunResult, run_suite
from promptgress.store import (
    ResultStore,
    stored_run_to_suite_run,
    suite_run_to_stored_run,
)

app = typer.Typer(help="REGTEST: git-aware prompt regression testing for Python teams.")


class ReportFormat(str, Enum):
    """Output formats accepted by ``regtest report``."""

    MARKDOWN = "md"
    HTML = "html"
    JSON = "json"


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


def _execute_compare_against(
    suite: SuiteConfig,
    suite_path: Path,
    max_concurrency: int,
    against_ref: str,
) -> int:
    """Diff the current suite against itself as of a git ref.

    The baseline side is executed fresh from the ref's suite/prompt
    (never cached, never saved); the current side runs as normal.
    """
    try:
        repo_root = find_repo_root(suite_path.parent)
        try:
            suite_rel = suite_path.resolve().relative_to(repo_root.resolve())
        except ValueError as exc:
            raise GitError(
                f"suite file {suite_path} is outside the git repository at {repo_root}"
            ) from exc
        baseline_suite, baseline_template = load_suite_at_ref(
            against_ref, suite_rel, repo_dir=repo_root
        )
    except (GitError, SuiteError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        return 2

    # Run the old suite with its prompt inlined (read at the ref),
    # so prompt resolution cannot accidentally read working-tree files.
    baseline_for_run = baseline_suite.model_copy(
        update={"prompt": baseline_template, "prompt_file": None}
    )
    baseline_run, exit_code = _run_loaded_suite(
        baseline_for_run, suite_path, max_concurrency
    )
    if baseline_run is None:
        return exit_code
    baseline = suite_run_to_stored_run(baseline_run, git_ref=against_ref)

    current, exit_code = _run_loaded_suite(suite, suite_path, max_concurrency)
    if current is None:
        return exit_code

    if current.prompt_hash != baseline.prompt_hash:
        typer.echo(
            f"Warning: prompt has changed since baseline ({against_ref}).",
            err=True,
        )

    try:
        comparison = compare_runs(current, baseline, baseline_ref=against_ref)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        return 2
    print_comparison_results(comparison)
    return 1 if comparison.has_regressions else 0


def _execute_compare(
    suite_path: Path,
    max_concurrency: int,
    *,
    db_path: Path,
    against_ref: str | None = None,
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

    if against_ref is not None:
        return _execute_compare_against(suite, suite_path, max_concurrency, against_ref)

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


def _execute_report(
    report_format: ReportFormat,
    *,
    db_path: Path,
    output: Path | None,
    compare_report: bool = False,
) -> int:
    """Render the latest saved run — or its baseline comparison.

    Reporting is read-only and never gates: a latest run whose
    assertions (or regressions) failed still reports with exit 0.
    With ``compare_report``, the latest run must be distinct from
    the suite's baseline run; otherwise there is nothing to diff.
    """
    if not db_path.is_file():
        typer.echo(
            f"Error: No runs found (no database at {db_path}). "
            "Run a suite first with 'regtest run ...'.",
            err=True,
        )
        return 2

    baseline = None
    try:
        with ResultStore(db_path) as store:
            latest = store.get_latest_run_overall()
            if latest is not None and compare_report:
                baseline = store.get_baseline_run(latest.suite_name)
    except (OSError, sqlite3.Error) as exc:
        typer.echo(f"Error: Failed to read runs from {db_path}: {exc}", err=True)
        return 3

    if latest is None:
        typer.echo(
            f"Error: No runs found in {db_path}. "
            "Run a suite first with 'regtest run ...'.",
            err=True,
        )
        return 2

    if compare_report:
        if baseline is None:
            typer.echo(
                f"Error: No baseline found for suite {latest.suite_name!r} "
                f"in {db_path}. Run 'regtest run ... --save-baseline' first.",
                err=True,
            )
            return 2
        if latest.id == baseline.id:
            typer.echo(
                f"Error: Latest run #{latest.id} is the baseline itself; "
                "run the suite again (without --save-baseline) first.",
                err=True,
            )
            return 2

        current = stored_run_to_suite_run(latest)
        if current.prompt_hash != baseline.prompt_hash:
            typer.echo(
                f"Warning: prompt has changed since baseline (run #{baseline.id}).",
                err=True,
            )
        comparison = compare_runs(current, baseline)
        if report_format is ReportFormat.JSON:
            text = render_comparison_json(comparison)
        elif report_format is ReportFormat.HTML:
            text = render_comparison_html(comparison)
        else:
            text = render_comparison_markdown(comparison)
    else:
        run = stored_run_to_suite_run(latest)
        if report_format is ReportFormat.JSON:
            text = render_run_json(run)
        elif report_format is ReportFormat.HTML:
            text = render_run_html(run)
        else:
            text = render_run_markdown(run)

    if output is None:
        typer.echo(text, nl=False)
        return 0

    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    except OSError as exc:
        typer.echo(f"Error: Failed to write report to {output}: {exc}", err=True)
        return 3
    typer.echo(f"Report written to {output}")
    return 0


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
    against_ref: Annotated[
        str | None,
        typer.Option(
            "--against",
            help=(
                "Compare against the suite as of this git ref "
                "(branch, tag, or commit) instead of the stored baseline."
            ),
        ),
    ] = None,
) -> None:
    """Run a suite and diff it against its baseline (stored or at a ref)."""
    raise typer.Exit(
        _execute_compare(
            suite_path,
            max_concurrency,
            db_path=db_path,
            against_ref=against_ref,
        )
    )


@app.command()
def report(
    report_format: Annotated[
        ReportFormat,
        typer.Option(
            "--format",
            help="Report format: md (default), html, or json.",
        ),
    ] = ReportFormat.MARKDOWN,
    db_path: Annotated[
        Path,
        typer.Option(
            "--db-path",
            help="Where runs are stored (default: .regtest/regtest.db).",
        ),
    ] = Path(".regtest/regtest.db"),
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            help="Write the report to this file instead of stdout.",
        ),
    ] = None,
    compare: Annotated[
        bool,
        typer.Option(
            "--compare",
            help="Render latest run vs its suite's baseline instead of the run.",
        ),
    ] = False,
) -> None:
    """Render the latest saved run (or its baseline comparison)."""
    raise typer.Exit(
        _execute_report(
            report_format,
            db_path=db_path,
            output=output,
            compare_report=compare,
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
