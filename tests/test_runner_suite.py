"""Tests for run_suite: concurrency, ordering, fail-fast, counts."""

import asyncio
from pathlib import Path

import pytest

from promptgress.config import SuiteConfig
from promptgress.providers.base import Provider, ProviderError, ProviderResponse
from promptgress.providers.mock import MockProvider
from promptgress.runner import RunnerError, run_suite


def make_suite(provider: str = "mock/echo", **overrides: object) -> SuiteConfig:
    data: dict = {
        "name": "summarizer",
        "provider": provider,
        "prompt": "Summarize: {text}",
        "tests": [
            {
                "id": "has-cat",
                "vars": {"text": "The cat sat."},
                "assert": [{"type": "contains", "value": "cat"}],
            },
            {
                "id": "has-dog",
                "vars": {"text": "The dog sat."},
                "assert": [{"type": "contains", "value": "cat"}],
            },
        ],
    }
    data.update(overrides)
    return SuiteConfig.model_validate(data)


class DelayedProvider(Provider):
    """Sleeps longer for prompts containing 'slow', to invert finish order."""

    async def complete(self, prompt: str) -> ProviderResponse:
        tents = 0.05 if "slow" in prompt else 0.02 if "medium" in prompt else 0.0
        await asyncio.sleep(tents)
        return ProviderResponse(text=prompt, latency_ms=tents * 1000)


class TrackingProvider(Provider):
    """Records how many complete() calls ran at the same time."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.current = 0
        self.max_seen = 0
        self.calls = 0

    async def complete(self, prompt: str) -> ProviderResponse:
        self.calls += 1
        self.current += 1
        self.max_seen = max(self.max_seen, self.current)
        try:
            await asyncio.sleep(0.02)
            return ProviderResponse(text=prompt, latency_ms=20.0)
        finally:
            self.current -= 1


class BrokenProvider(Provider):
    async def complete(self, prompt: str) -> ProviderResponse:
        raise ProviderError("provider is down")


@pytest.mark.asyncio
async def test_run_suite_with_explicit_provider() -> None:
    suite = make_suite()
    run = await run_suite(
        suite, MockProvider(model="echo"), suite_dir=Path("."), max_concurrency=2
    )

    assert run.suite_name == "summarizer"
    assert run.provider == "mock/echo"
    assert run.total == 2
    assert run.passed_count == 1
    assert run.failed_count == 1
    assert run.all_passed is False
    assert [r.test_id for r in run.results] == ["has-cat", "has-dog"]


@pytest.mark.asyncio
async def test_run_suite_defaults_to_provider_from_suite() -> None:
    run = await run_suite(make_suite(), suite_dir=Path("."))

    assert run.results[0].output == "Summarize: The cat sat."
    assert run.results[0].passed is True


@pytest.mark.asyncio
async def test_results_keep_suite_order_despite_completion_order() -> None:
    suite = make_suite(
        prompt="Say {word}",
        tests=[
            {
                "id": "first-slow",
                "vars": {"word": "slow"},
                "assert": [{"type": "contains", "value": "slow"}],
            },
            {
                "id": "second-fast",
                "vars": {"word": "fast"},
                "assert": [{"type": "contains", "value": "fast"}],
            },
            {
                "id": "third-medium",
                "vars": {"word": "medium"},
                "assert": [{"type": "contains", "value": "medium"}],
            },
        ],
    )

    run = await run_suite(suite, DelayedProvider(model="delayed"), suite_dir=Path("."))

    assert [r.test_id for r in run.results] == [
        "first-slow",
        "second-fast",
        "third-medium",
    ]
    assert run.all_passed is True


@pytest.mark.asyncio
async def test_concurrency_is_bounded_by_semaphore() -> None:
    suite = make_suite(
        tests=[
            {
                "id": f"t{i}",
                "vars": {"text": f"case {i}"},
                "assert": [{"type": "contains", "value": "case"}],
            }
            for i in range(6)
        ]
    )
    provider = TrackingProvider(model="tracking")

    run = await run_suite(suite, provider, suite_dir=Path("."), max_concurrency=2)

    assert run.total == 6
    assert provider.calls == 6
    assert provider.max_seen == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, -1])
async def test_invalid_max_concurrency_rejected(limit: int) -> None:
    with pytest.raises(RunnerError, match="max_concurrency"):
        await run_suite(make_suite(), suite_dir=Path("."), max_concurrency=limit)


@pytest.mark.asyncio
async def test_missing_prompt_file_fails_before_any_provider_call(
    tmp_path: Path,
) -> None:
    suite = make_suite(prompt=None, prompt_file="missing.txt")
    provider = TrackingProvider(model="tracking")

    with pytest.raises(RunnerError, match="Prompt file not found"):
        await run_suite(suite, provider, suite_dir=tmp_path)

    assert provider.calls == 0


@pytest.mark.asyncio
async def test_unknown_suite_provider_is_provider_error() -> None:
    with pytest.raises(ProviderError, match="Unknown provider 'nope'"):
        await run_suite(make_suite(provider="nope/model"), suite_dir=Path("."))


@pytest.mark.asyncio
async def test_provider_error_propagates_from_run_suite() -> None:
    with pytest.raises(ProviderError, match="provider is down"):
        await run_suite(
            make_suite(), BrokenProvider(model="broken"), suite_dir=Path(".")
        )
