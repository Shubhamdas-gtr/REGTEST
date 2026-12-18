"""Tests for the Provider base class contract (offline, deterministic)."""

from dataclasses import FrozenInstanceError

import pytest

from promptgress.providers.base import Provider, ProviderResponse


class DummyProvider(Provider):
    """Minimal concrete provider used only to test the base contract."""

    async def complete(self, prompt: str) -> ProviderResponse:
        return ProviderResponse(
            text=f"echo: {prompt}",
            latency_ms=1.0,
            tokens_in=1,
            tokens_out=2,
        )


def test_base_provider_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        Provider(model="echo")  # type: ignore[abstract]


def test_incomplete_subclass_cannot_be_instantiated() -> None:
    class IncompleteProvider(Provider):
        pass

    with pytest.raises(TypeError):
        IncompleteProvider(model="echo")  # type: ignore[abstract]


def test_empty_model_rejected() -> None:
    with pytest.raises(ValueError, match="model"):
        DummyProvider(model="  ")


def test_params_are_copied_not_aliased() -> None:
    params = {"temperature": 0}
    provider = DummyProvider(model="echo", params=params)

    params["temperature"] = 99

    assert provider.model == "echo"
    assert provider.params == {"temperature": 0}


@pytest.mark.asyncio
async def test_concrete_provider_complete_returns_response() -> None:
    provider = DummyProvider(model="echo")

    response = await provider.complete("hello")

    assert response.text == "echo: hello"
    assert response.latency_ms == 1.0
    assert response.tokens_in == 1
    assert response.tokens_out == 2


def test_response_is_immutable() -> None:
    response = ProviderResponse(text="hi", latency_ms=0.5)

    assert response.tokens_in is None
    assert response.tokens_out is None
    with pytest.raises(FrozenInstanceError):
        response.text = "changed"  # type: ignore[misc]
