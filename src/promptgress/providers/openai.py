"""OpenAIProvider: talk to the OpenAI Chat Completions API over HTTP.

Wire shape per the official docs (POST /v1/chat/completions):
request  {"model", "messages": [{"role": "user", "content": …}], …params}
response {"choices": [{"message": {"content": …}}],
          "usage": {"prompt_tokens": …, "completion_tokens": …}}

Implemented with raw httpx (like OllamaProvider) rather than the SDK:
consistent transport injection for offline tests, consistent error
normalisation, and no SDK-version coupling. The API key comes from
the OPENAI_API_KEY environment variable (or an explicit argument);
it is sent only in the Authorization header and never logged.
Cost is left unknown (None): the API reports tokens, not prices, and
inventing a pricing table would silently go stale.
"""

import os
import time
from typing import Any

import httpx

from promptgress.providers.base import Provider, ProviderError, ProviderResponse

_DEFAULT_BASE_URL = "https://api.openai.com/v1"
_API_KEY_ENV_VAR = "OPENAI_API_KEY"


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


class OpenAIProvider(Provider):
    """Provider backed by OpenAI's Chat Completions API.

    Args:
        model: Model name, e.g. ``"gpt-4o-mini"``.
        params: Extra request fields (e.g. ``temperature``), flattened
            to the top level; cannot override ``model``/``messages``.
        api_key: API key override. Defaults to ``OPENAI_API_KEY``.
        base_url: API base URL (``https://api.openai.com/v1`` default).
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
                "OpenAIProvider needs an API key (bring your own key)"
            )
        if not base_url.strip():
            raise ValueError("base_url must not be empty")
        self._api_key: str = resolved_key
        self.base_url: str = base_url.rstrip("/")
        self.timeout: float = timeout
        self._transport: httpx.AsyncBaseTransport | None = transport

    async def complete(self, prompt: str) -> ProviderResponse:
        """Generate a chat completion for ``prompt`` (single user message)."""
        payload: dict[str, Any] = {
            "model": self.model,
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
                headers={"Authorization": f"Bearer {self._api_key}"},
            ) as client:
                response = await client.post("/chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"OpenAI request failed for model {self.model!r}: {exc}"
            ) from exc
        latency_ms = (time.perf_counter() - started) * 1000

        if response.status_code != 200:
            raise ProviderError(
                f"OpenAI returned HTTP {response.status_code} for model "
                f"{self.model!r}: {_error_detail(response)}"
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(
                f"OpenAI returned invalid JSON for model {self.model!r}"
            ) from exc

        content = None
        usage: dict[str, Any] = {}
        if isinstance(data, dict):
            choices = data.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                message = choices[0].get("message")
                if isinstance(message, dict):
                    content = message.get("content")
            raw_usage = data.get("usage")
            if isinstance(raw_usage, dict):
                usage = raw_usage

        if not isinstance(content, str):
            raise ProviderError(
                f"OpenAI response for model {self.model!r} is missing "
                "choices[0].message.content text"
            )

        return ProviderResponse(
            text=content,
            latency_ms=latency_ms,
            tokens_in=_optional_token_count(usage.get("prompt_tokens")),
            tokens_out=_optional_token_count(usage.get("completion_tokens")),
            cost=None,
        )
