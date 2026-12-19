"""Tests for OpenAIProvider with mocked httpx transport (no live calls)."""

import json
from collections.abc import Callable

import httpx
import pytest

from promptgress.config import SuiteConfig
from promptgress.providers.base import ProviderError
from promptgress.providers.openai import OpenAIProvider
from promptgress.providers.registry import get_provider


def make_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    params: dict | None = None,
    api_key: str | None = "test-key",
) -> OpenAIProvider:
    return OpenAIProvider(
        model="gpt-4o-mini",
        params=params,
        api_key=api_key,
        transport=httpx.MockTransport(handler),
    )


def success_handler(captured: dict) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["authorization"] = request.headers.get("authorization")
        captured["json"] = json.loads(request.content.decode())
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-123",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Hello there"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 13,
                    "completion_tokens": 18,
                    "total_tokens": 31,
                },
            },
        )

    return handler


@pytest.mark.asyncio
async def test_complete_posts_chat_completion_and_parses_response() -> None:
    captured: dict = {}
    provider = make_provider(success_handler(captured), params={"temperature": 0})

    response = await provider.complete("Say hello")

    assert captured["path"] == "/v1/chat/completions"
    assert captured["authorization"] == "Bearer test-key"
    assert captured["json"] == {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "Say hello"}],
        "temperature": 0,
    }
    assert response.text == "Hello there"
    assert response.latency_ms >= 0.0
    assert response.tokens_in == 13
    assert response.tokens_out == 18
    assert response.cost is None


@pytest.mark.asyncio
async def test_no_params_omits_extra_fields() -> None:
    captured: dict = {}

    await make_provider(success_handler(captured)).complete("hi")

    assert captured["json"] == {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "hi"}],
    }


@pytest.mark.asyncio
async def test_params_cannot_override_model_or_messages() -> None:
    captured: dict = {}
    provider = make_provider(
        success_handler(captured),
        params={"model": "evil", "messages": [], "temperature": 0.2},
    )

    await provider.complete("original prompt")

    assert captured["json"]["model"] == "gpt-4o-mini"
    assert captured["json"]["messages"] == [
        {"role": "user", "content": "original prompt"}
    ]
    assert captured["json"]["temperature"] == 0.2


@pytest.mark.asyncio
async def test_api_key_falls_back_to_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "env-key")
    captured: dict = {}

    await make_provider(success_handler(captured), api_key=None).complete("hi")

    assert captured["authorization"] == "Bearer env-key"


@pytest.mark.parametrize("env_value", [None, "", "   "])
def test_missing_api_key_rejected(
    monkeypatch: pytest.MonkeyPatch, env_value: str | None
) -> None:
    if env_value is None:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("OPENAI_API_KEY", env_value)

    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        OpenAIProvider(
            model="gpt-4o-mini", transport=httpx.MockTransport(success_handler({}))
        )


@pytest.mark.asyncio
async def test_http_error_status_raises_without_leaking_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401, json={"error": {"message": "Incorrect API key provided"}}
        )

    with pytest.raises(ProviderError) as excinfo:
        await make_provider(handler).complete("hi")

    message = str(excinfo.value)
    assert "401" in message
    assert "Incorrect API key" in message
    assert "test-key" not in message


@pytest.mark.asyncio
async def test_connection_error_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderError, match="OpenAI request failed"):
        await make_provider(handler).complete("hi")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"content": None}}]},
        {"choices": [{"message": {"role": "assistant"}}]},
    ],
)
async def test_malformed_success_body_raises_provider_error(body: dict) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    with pytest.raises(ProviderError, match="response"):
        await make_provider(handler).complete("hi")


@pytest.mark.asyncio
async def test_invalid_json_body_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    with pytest.raises(ProviderError, match="invalid JSON"):
        await make_provider(handler).complete("hi")


def test_registry_builds_openai_provider_from_suite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    suite = SuiteConfig.model_validate(
        {
            "name": "s",
            "provider": "openai/gpt-4o-mini",
            "params": {"temperature": 0},
            "prompt": "Hi",
            "tests": [{"id": "t", "assert": [{"type": "contains", "value": "x"}]}],
        }
    )

    provider = get_provider(suite)

    assert isinstance(provider, OpenAIProvider)
    assert provider.model == "gpt-4o-mini"
    assert provider.params == {"temperature": 0}


def test_registry_openai_without_key_is_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    suite = SuiteConfig.model_validate(
        {
            "name": "s",
            "provider": "openai/gpt-4o-mini",
            "prompt": "Hi",
            "tests": [{"id": "t", "assert": [{"type": "contains", "value": "x"}]}],
        }
    )

    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        get_provider(suite)
