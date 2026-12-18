"""Tests for the provider registry/factory (offline, no provider calls)."""

import pytest

from promptgress.config import SuiteConfig
from promptgress.providers.base import ProviderError
from promptgress.providers.mock import MockProvider
from promptgress.providers.ollama import OllamaProvider
from promptgress.providers.registry import (
    available_providers,
    get_provider,
    get_provider_class,
    register_provider,
)


def make_suite(provider: str, params: dict | None = None) -> SuiteConfig:
    return SuiteConfig.model_validate(
        {
            "name": "s",
            "provider": provider,
            "params": params or {},
            "prompt": "Hi {text}",
            "tests": [
                {
                    "id": "t1",
                    "vars": {"text": "hello"},
                    "assert": [{"type": "contains", "value": "hello"}],
                }
            ],
        }
    )


def test_builtin_providers_are_registered() -> None:
    available = available_providers()

    assert "mock" in available
    assert "ollama" in available
    assert list(available) == sorted(available)


def test_get_provider_builds_mock_from_suite() -> None:
    provider = get_provider(make_suite("mock/echo"))

    assert isinstance(provider, MockProvider)
    assert provider.model == "echo"
    assert provider.params == {}


def test_get_provider_builds_ollama_from_suite() -> None:
    provider = get_provider(make_suite("ollama/llama3.2:3b", {"temperature": 0}))

    assert isinstance(provider, OllamaProvider)
    assert provider.model == "llama3.2:3b"
    assert provider.params == {"temperature": 0}


def test_unknown_provider_lists_available() -> None:
    with pytest.raises(ProviderError, match="Unknown provider 'nope'.*mock"):
        get_provider(make_suite("nope/model"))


def test_register_provider_decorator_adds_new_provider() -> None:
    @register_provider("dummy-for-test")
    class DummyProvider(MockProvider):
        pass

    assert get_provider_class("dummy-for-test") is DummyProvider

    with pytest.raises(ValueError, match="already registered"):
        register_provider("dummy-for-test")(DummyProvider)


def test_register_provider_rejects_empty_name() -> None:
    with pytest.raises(ValueError, match="name must not be empty"):
        register_provider("  ")
