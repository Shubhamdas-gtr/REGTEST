"""Tests for AnthropicProvider with mocked httpx transport (no live calls)."""

import json
from collections.abc import Callable

import httpx
import pytest

from promptgress.config import SuiteConfig
from promptgress.providers.anthropic import AnthropicProvider
from promptgress.providers.base import ProviderError
from promptgress.providers.registry import get_provider


def make_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    params: dict | None = None,
    api_key: str | None = "test-key",
) -> AnthropicProvider:
    return AnthropicProvider(
        model="claude-sonnet-4-6",
        params=params,
        api_key=api_key,
        transport=httpx.MockTransport(handler),
    )


def success_handler(captured: dict) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["x-api-key"] = request.headers.get("x-api-key")
        captured["anthropic-version"] = request.headers.get("anthropic-version")
        captured["json"] = json.loads(request.content.decode())
        return httpx.Response(
            200,
            json={
                "id": "msg_123",
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "", "signature": "sig"},
                    {"type": "text", "text": "Hello"},
                    {"type": "text", "text": " world"},
                ],
                "model": "claude-sonnet-4-6",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 12, "output_tokens": 6},
            },
        )

    return handler


@pytest.mark.asyncio
async def test_complete_posts_message_and_joins_text_blocks() -> None:
    captured: dict = {}
    provider = make_provider(success_handler(captured), params={"temperature": 0})

    response = await provider.complete("Say hello")

    assert captured["path"] == "/v1/messages"
    assert captured["x-api-key"] == "test-key"
    assert captured["anthropic-version"] == "2026-10-21"
    assert captured["json"] == {
        "model": "claude-sonnet-4-6",
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": "Say hello"}],
        "temperature": 0,
    }
    assert response.text == "Hello world"  # thinking block ignored, no separator
    assert response.latency_ms >= 0.0
    assert response.tokens_in == 12
    assert response.tokens_out == 6
    assert response.cost is None


@pytest.mark.asyncio
async def test_max_tokens_param_overrides_default() -> None:
    captured: dict = {}

    await make_provider(
        success_handler(captured), params={"max_tokens": 2048}
    ).complete("hi")

    assert captured["json"]["max_tokens"] == 2048


@pytest.mark.asyncio
async def test_params_cannot_override_model_or_messages() -> None:
    captured: dict = {}
    provider = make_provider(
        success_handler(captured),
        params={"model": "evil", "messages": [], "temperature": 0.2},
    )

    await provider.complete("original prompt")

    assert captured["json"]["model"] == "claude-sonnet-4-6"
    assert captured["json"]["messages"] == [
        {"role": "user", "content": "original prompt"}
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_max_tokens", ["1024", 0, -1, True, 1.5])
async def test_invalid_max_tokens_param_rejected_before_call(
    bad_max_tokens: object,
) -> None:
    captured: dict = {}
    provider = make_provider(
        success_handler(captured), params={"max_tokens": bad_max_tokens}
    )

    with pytest.raises(ProviderError, match="max_tokens"):
        await provider.complete("hi")

    assert captured == {}


@pytest.mark.asyncio
async def test_api_key_falls_back_to_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-key")
    captured: dict = {}

    await make_provider(success_handler(captured), api_key=None).complete("hi")

    assert captured["x-api-key"] == "env-key"


@pytest.mark.parametrize("env_value", [None, "", "   "])
def test_missing_api_key_rejected(
    monkeypatch: pytest.MonkeyPatch, env_value: str | None
) -> None:
    if env_value is None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_API_KEY", env_value)

    with pytest.raises(ProviderError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider(
            model="claude-sonnet-4-6",
            transport=httpx.MockTransport(success_handler({})),
        )


@pytest.mark.asyncio
async def test_http_error_status_raises_without_leaking_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "type": "error",
                "error": {
                    "type": "authentication_error",
                    "message": "invalid x-api-key",
                },
            },
        )

    with pytest.raises(ProviderError) as excinfo:
        await make_provider(handler).complete("hi")

    message = str(excinfo.value)
    assert "401" in message
    assert "invalid x-api-key" in message
    assert "test-key" not in message


@pytest.mark.asyncio
async def test_connection_error_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderError, match="Anthropic request failed"):
        await make_provider(handler).complete("hi")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"content": []},
        {"content": [{"type": "thinking", "thinking": "x"}]},
        {"content": [{"type": "text", "text": 42}]},
    ],
)
async def test_malformed_success_body_raises_provider_error(body: dict) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    with pytest.raises(ProviderError, match="content"):
        await make_provider(handler).complete("hi")


@pytest.mark.asyncio
async def test_invalid_json_body_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    with pytest.raises(ProviderError, match="invalid JSON"):
        await make_provider(handler).complete("hi")


def test_registry_builds_anthropic_provider_from_suite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    suite = SuiteConfig.model_validate(
        {
            "name": "s",
            "provider": "anthropic/claude-sonnet-4-6",
            "params": {"max_tokens": 2048},
            "prompt": "Hi",
            "tests": [{"id": "t", "assert": [{"type": "contains", "value": "x"}]}],
        }
    )

    provider = get_provider(suite)

    assert isinstance(provider, AnthropicProvider)
    assert provider.model == "claude-sonnet-4-6"
    assert provider.params == {"max_tokens": 2048}


def test_registry_anthropic_without_key_is_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    suite = SuiteConfig.model_validate(
        {
            "name": "s",
            "provider": "anthropic/claude-sonnet-4-6",
            "prompt": "Hi",
            "tests": [{"id": "t", "assert": [{"type": "contains", "value": "x"}]}],
        }
    )

    with pytest.raises(ProviderError, match="ANTHROPIC_API_KEY"):
        get_provider(suite)
