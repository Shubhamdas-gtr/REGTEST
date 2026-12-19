"""Comparator: diff a current run against a stored baseline run.

Pure logic (no I/O): the CLI loads the baseline from the store and
hands both sides here.

Classification per test id present on both sides:
    regressed  baseline passed, current failed
    improved   baseline failed, current passed
    changed    same pass/fail, but output or assertion scores differ
    unchanged  same pass/fail, same output and scores
Ids only in the current run are ``added``; only in the baseline,
``removed`` (neither counts as a regression).
"""

from dataclasses import dataclass
from typing import Literal

from promptgress.runner import SuiteRunResult, TestCaseResult
from promptgress.store import StoredCaseResult, StoredRun

ComparisonStatus = Literal[
    "regressed", "improved", "changed", "unchanged", "added", "removed"
]


@dataclass(frozen=True)
class CaseComparison:
    """Diff outcome for one test id; missing-unpassed sides are None."""

    test_id: str
    status: ComparisonStatus
    baseline_passed: bool | None
    current_passed: bool | None
    baseline_output: str | None
    current_output: str | None


@dataclass(frozen=True)
class SuiteComparison:
    """All per-case diffs for one suite, plus convenience counts.

    ``baseline_run_id`` identifies a stored baseline run; for
    ``compare --against`` the baseline is a git ref instead, carried
    in ``baseline_ref`` (and ``baseline_run_id`` is then 0).
    """

    suite_name: str
    baseline_run_id: int
    comparisons: list[CaseComparison]
    baseline_ref: str | None = None

    def count(self, status: ComparisonStatus) -> int:
        """Return how many cases have the given status."""
        return sum(case.status == status for case in self.comparisons)

    @property
    def regressed_count(self) -> int:
        """Cases that went from passing to failing."""
        return self.count("regressed")

    @property
    def improved_count(self) -> int:
        """Cases that went from failing to passing."""
        return self.count("improved")

    @property
    def changed_count(self) -> int:
        """Cases with same pass/fail but different output or scores."""
        return self.count("changed")

    @property
    def unchanged_count(self) -> int:
        """Cases identical in pass/fail, output, and scores."""
        return self.count("unchanged")

    @property
    def added_count(self) -> int:
        """Cases present only in the current run."""
        return self.count("added")

    @property
    def removed_count(self) -> int:
        """Cases present only in the baseline."""
        return self.count("removed")

    @property
    def has_regressions(self) -> bool:
        """True when at least one case regressed (CLI exit 1 condition)."""
        return self.regressed_count > 0


def _current_scores(case: TestCaseResult) -> tuple[tuple[str, float | None], ...]:
    return tuple(
        (config.type, result.score) for config, result in case.assertion_results
    )


def _baseline_scores(case: StoredCaseResult) -> tuple[tuple[str, float | None], ...]:
    return tuple((assertion.type, assertion.score) for assertion in case.assertions)


def _classify(baseline: StoredCaseResult, current: TestCaseResult) -> ComparisonStatus:
    if baseline.passed and not current.passed:
        return "regressed"
    if not baseline.passed and current.passed:
        return "improved"
    if baseline.output != current.output or _baseline_scores(
        baseline
    ) != _current_scores(current):
        return "changed"
    return "unchanged"


def compare_runs(
    current: SuiteRunResult,
    baseline: StoredRun,
    *,
    baseline_ref: str | None = None,
) -> SuiteComparison:
    """Compare a current run against a baseline run, by test id.

    Args:
        current: The run just executed.
        baseline: The baseline run of the same suite — either loaded
            from the store or freshly executed from a git ref.
        baseline_ref: Label for a git-ref baseline (``--against``);
            stored-baseline comparisons leave this as None and
            identify the baseline by ``baseline.id`` instead.

    Returns:
        Per-case comparisons: current cases in suite order first
        (including ``added``), then ``removed`` cases in baseline order.

    Raises:
        ValueError: If the runs belong to different suites.
    """
    if current.suite_name != baseline.suite_name:
        raise ValueError(
            f"cannot compare different suites: {current.suite_name!r} "
            f"(current) vs {baseline.suite_name!r} (baseline)"
        )

    baseline_by_id = {case.test_id: case for case in baseline.results}
    current_ids = {case.test_id for case in current.results}

    comparisons: list[CaseComparison] = []
    for case in current.results:
        base = baseline_by_id.get(case.test_id)
        if base is None:
            comparisons.append(
                CaseComparison(
                    test_id=case.test_id,
                    status="added",
                    baseline_passed=None,
                    current_passed=case.passed,
                    baseline_output=None,
                    current_output=case.output,
                )
            )
        else:
            comparisons.append(
                CaseComparison(
                    test_id=case.test_id,
                    status=_classify(base, case),
                    baseline_passed=base.passed,
                    current_passed=case.passed,
                    baseline_output=base.output,
                    current_output=case.output,
                )
            )

    for base in baseline.results:
        if base.test_id not in current_ids:
            comparisons.append(
                CaseComparison(
                    test_id=base.test_id,
                    status="removed",
                    baseline_passed=base.passed,
                    current_passed=None,
                    baseline_output=base.output,
                    current_output=None,
                )
            )

    return SuiteComparison(
        suite_name=current.suite_name,
        baseline_run_id=baseline.id,
        comparisons=comparisons,
        baseline_ref=baseline_ref,
    )
