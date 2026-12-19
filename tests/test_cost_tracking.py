"""Tests for cost tracking plumbing (provider -> run -> store -> reports)."""

import math

import pytest

from promptgress.assertions.base import AssertionResult
from promptgress.config import AssertionConfig
from promptgress.config import TestCaseConfig as CaseConfig
from promptgress.providers.base import Provider, ProviderResponse
from promptgress.providers.mock import MockProvider
from promptgress.reporters.html import render_run_html
from promptgress.reporters.markdown import render_run_markdown
from promptgress.runner import SuiteRunResult, run_test_case
from promptgress.runner import TestCaseResult as CaseResult
from promptgress.store import ResultStore


def make_case(cost: float | None) -> CaseResult:
    return CaseResult(
        test_id="t",
        output="x",
        passed=True,
        assertion_results=[
            (
                AssertionConfig(type="contains", value="x"),
                AssertionResult(passed=True),
            )
        ],
        latency_ms=0.0,
        cost=cost,
    )


def make_run(costs: list[float | None]) -> SuiteRunResult:
    return SuiteRunResult(
        suite_name="s",
        provider="mock/echo",
        results=[make_case(cost) for cost in costs],
    )


def test_response_cost_defaults_to_none() -> None:
    assert ProviderResponse(text="x", latency_ms=0.0).cost is None
    assert ProviderResponse(text="x", latency_ms=0.0, cost=0.0).cost == 0.0


@pytest.mark.parametrize("bad_cost", [-0.01, math.inf, math.nan])
def test_response_cost_must_be_finite_and_non_negative(bad_cost: float) -> None:
    with pytest.raises(ValueError, match="cost"):
        ProviderResponse(text="x", latency_ms=0.0, cost=bad_cost)


@pytest.mark.asyncio
async def test_mock_provider_reports_zero_cost() -> None:
    response = await MockProvider(model="echo").complete("hi")
    assert response.cost == 0.0


def test_total_cost_sums_only_when_all_cases_known() -> None:
    assert make_run([0.5, 0.25]).total_cost == pytest.approx(0.75)
    assert make_run([0.5, None]).total_cost is None
    assert make_run([]).total_cost == 0.0


@pytest.mark.asyncio
async def test_runner_copies_provider_cost_to_case_result() -> None:
    class PricedProvider(Provider):
        async def complete(self, prompt: str) -> ProviderResponse:
            return ProviderResponse(text=prompt, latency_ms=0.0, cost=0.25)

    case = CaseConfig(
        id="t",
        vars={},
        assert_=[AssertionConfig(type="contains", value="x")],
    )
    result = await run_test_case(case, PricedProvider(model="p"), "x")

    assert result.cost == 0.25


def test_store_saves_computed_total_cost(tmp_path) -> None:
    run = make_run([0.5, 0.25])
    with ResultStore(tmp_path / "db.sqlite") as store:
        run_id = store.save_run(run, prompt_hash="h")
        stored = store.get_run(run_id)

    assert stored is not None
    assert stored.total_cost == pytest.approx(0.75)


def test_store_total_cost_unknown_when_any_case_unknown(tmp_path) -> None:
    run = make_run([0.5, None])
    with ResultStore(tmp_path / "db.sqlite") as store:
        run_id = store.save_run(run, prompt_hash="h")
        stored = store.get_run(run_id)

    assert stored is not None
    assert stored.total_cost is None


def test_markdown_and_html_surface_costs() -> None:
    run = make_run([0.5, 0.25])

    markdown = render_run_markdown(run)
    assert "- Total cost: $0.7500" in markdown

    html = render_run_html(run)
    assert "<li>Total cost: $0.7500</li>" in html

    unknown = make_run([None])
    assert "- Total cost: unknown" in render_run_markdown(unknown)
    assert "<li>Total cost: unknown</li>" in render_run_html(unknown)
