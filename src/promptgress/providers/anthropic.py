"""AnthropicProvider: talk to the Anthropic Messages API over HTTP.

Wire shape per the official docs (POST /v1/messages):
request  {"model", "max_tokens" (required), "messages": […], …params}
         headers: x-api-key, anthropic-version
response {"content": [{"type": "text", "text": …}, …],
          "usage": {"input_tokens": …, "output_tokens": …}}

Implemented with raw httpx (like the Ollama/OpenAI providers):
consistent transport injection for offline tests and consistent
error normalisation. The key comes from ANTHROPIC_API_KEY and is
never logged. Cost stays unknown (None): the API reports tokens,
not prices.
"""

import os
import time
from typing import Any

import httpx

from promptgress.providers.base import Provider, ProviderError, ProviderResponse

_DEFAULT_BASE_URL = "https://api.anthropic.com"
_API_KEY_ENV_VAR = "ANTHROPIC_API_KEY"
# Pinned API version from the official Messages API examples.
_API_VERSION = "2026-10-21"
_DEFAULT_MAX_TOKENS = 1024


def _optional_token_count(value: object) -> int | None:
    """Return ``value`` if it is a real int (not bool), else ``None``."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _error_detail(response: httpx.Response) -> str:
    """Extract a short, key-free error detail from an API error body."""
    try:
        data = response.json()
    except ValueError:
        return response.text[:500]
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"][:500]
    return response.text[:500]


def _extract_text(data: object) -> str | None:
    """Join all text content blocks; None when there are none/bad ones."""
    if not isinstance(data, dict):
        return None
    content = data.get("content")
    if not isinstance(content, list):
        return None
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if not isinstance(text, str):
                return None
            parts.append(text)
    return "".join(parts) if parts else None


class AnthropicProvider(Provider):
    """Provider backed by Anthropic's Messages API.

    Args:
        model: Model name, e.g. ``"claude-sonnet-4-6"``.
        params: Extra request fields (e.g. ``temperature`` on models
            that accept it, ``max_tokens`` to override the default).
            Cannot override ``model``/``messages``.
        api_key: API key override. Defaults to ``ANTHROPIC_API_KEY``.
        base_url: API base URL (``https://api.anthropic.com`` default).
        timeout: Per-request timeout in seconds.
        transport: Optional httpx transport (tests pass a MockTransport).

    Raises:
        ProviderError: At construction, if no API key is available.
    """

    def __init__(
        self,
        model: str,
        params: dict[str, Any] | None = None,
        *,
        api_key: str | None = None,
        base_url: str = _DEFAULT_BASE_URL,
        timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(model=model, params=params)
        resolved_key = (
            api_key if api_key is not None else os.environ.get(_API_KEY_ENV_VAR) or ""
        ).strip()
        if not resolved_key:
            raise ProviderError(
                f"{_API_KEY_ENV_VAR} environment variable is not set; "
                "AnthropicProvider needs an API key (bring your own key)"
            )
        if not base_url.strip():
            raise ValueError("base_url must not be empty")
        self._api_key: str = resolved_key
        self.base_url: str = base_url.rstrip("/")
        self.timeout: float = timeout
        self._transport: httpx.AsyncBaseTransport | None = transport

    async def complete(self, prompt: str) -> ProviderResponse:
        """Generate a message for ``prompt`` (single user message)."""
        max_tokens = self.params.get("max_tokens", _DEFAULT_MAX_TOKENS)
        if (
            not isinstance(max_tokens, int)
            or isinstance(max_tokens, bool)
            or max_tokens < 1
        ):
            raise ProviderError(
                "Anthropic max_tokens param must be a positive integer, "
                f"got {max_tokens!r}"
            )

        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        for key, value in self.params.items():
            if key not in payload:
                payload[key] = value

        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=self._transport,
                headers={
                    "x-api-key": self._api_key,
                    "anthropic-version": _API_VERSION,
                },
            ) as client:
                response = await client.post("/v1/messages", json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Anthropic request failed for model {self.model!r}: {exc}"
            ) from exc
        latency_ms = (time.perf_counter() - started) * 1000

        if response.status_code != 200:
            raise ProviderError(
                f"Anthropic returned HTTP {response.status_code} for model "
                f"{self.model!r}: {_error_detail(response)}"
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(
                f"Anthropic returned invalid JSON for model {self.model!r}"
            ) from exc

        text = _extract_text(data)
        if text is None:
            raise ProviderError(
                f"Anthropic response for model {self.model!r} is missing "
                "content text blocks"
            )

        usage: dict[str, Any] = {}
        if isinstance(data, dict) and isinstance(data.get("usage"), dict):
            usage = data["usage"]

        return ProviderResponse(
            text=text,
            latency_ms=latency_ms,
            tokens_in=_optional_token_count(usage.get("input_tokens")),
            tokens_out=_optional_token_count(usage.get("output_tokens")),
            cost=None,
        )
