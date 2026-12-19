"""Tests for OllamaProvider with a mocked httpx transport (offline)."""

import json
from collections.abc import Callable

import httpx
import pytest

from promptgress.providers.base import ProviderError
from promptgress.providers.ollama import OllamaProvider


def make_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    params: dict | None = None,
) -> OllamaProvider:
    return OllamaProvider(
        model="llama3.2:3b",
        params=params,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_complete_posts_generate_request_and_parses_response() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["json"] = json.loads(request.content.decode())
        return httpx.Response(
            200,
            json={
                "model": "llama3.2:3b",
                "response": "The cat sat.",
                "done": True,
                "total_duration": 5_000_000,  # nanoseconds -> 5.0 ms
                "prompt_eval_count": 11,
                "eval_count": 18,
            },
        )

    provider = make_provider(handler, params={"temperature": 0})
    response = await provider.complete("Summarize: ...")

    assert captured["path"] == "/api/generate"
    assert captured["json"] == {
        "model": "llama3.2:3b",
        "prompt": "Summarize: ...",
        "stream": False,
        "options": {"temperature": 0},
    }
    assert response.text == "The cat sat."
    assert response.latency_ms == 5.0
    assert response.tokens_in == 11
    assert response.tokens_out == 18
    assert response.cost == 0.0


@pytest.mark.asyncio
async def test_no_params_omits_options() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["json"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"response": "ok"})

    response = await make_provider(handler).complete("hi")

    assert "options" not in captured["json"]
    assert response.text == "ok"
    # No server-reported duration/counts -> measured latency, unknown tokens.
    assert response.latency_ms >= 0.0
    assert response.tokens_in is None
    assert response.tokens_out is None


@pytest.mark.asyncio
async def test_http_error_status_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    with pytest.raises(ProviderError, match="404"):
        await make_provider(handler).complete("hi")


@pytest.mark.asyncio
async def test_connection_error_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderError, match="Ollama"):
        await make_provider(handler).complete("hi")


@pytest.mark.asyncio
async def test_missing_response_text_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"done": True})

    with pytest.raises(ProviderError, match="response"):
        await make_provider(handler).complete("hi")


def test_empty_base_url_rejected() -> None:
    with pytest.raises(ValueError, match="base_url"):
        OllamaProvider(model="llama3.2:3b", base_url="  ")
