"""Tests for MockProvider: deterministic, offline, zero-cost."""

import pytest

from promptgress.providers.base import ProviderResponse
from promptgress.providers.mock import MockProvider


@pytest.mark.asyncio
async def test_echo_returns_prompt_verbatim() -> None:
    provider = MockProvider(model="echo")

    response = await provider.complete("Summarize: The cat sat on the mat.")

    assert response.text == "Summarize: The cat sat on the mat."
    assert response.latency_ms == 0.0
    assert response.tokens_in is None
    assert response.tokens_out is None
    assert response.cost == 0.0


@pytest.mark.asyncio
async def test_same_prompt_same_response_every_time() -> None:
    provider = MockProvider(model="echo")

    first = await provider.complete("hello")
    second = await provider.complete("hello")

    assert first == second == ProviderResponse(text="hello", latency_ms=0.0, cost=0.0)


@pytest.mark.asyncio
async def test_params_stored_but_do_not_change_output() -> None:
    provider = MockProvider(model="echo", params={"temperature": 0})

    response = await provider.complete("hello")

    assert provider.model == "echo"
    assert provider.params == {"temperature": 0}
    assert response.text == "hello"


@pytest.mark.asyncio
async def test_empty_and_unicode_prompts_pass_through() -> None:
    provider = MockProvider(model="echo")

    assert (await provider.complete("")).text == ""
    assert (await provider.complete("héllo 🌍")).text == "héllo 🌍"
