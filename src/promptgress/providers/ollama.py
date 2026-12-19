"""OllamaProvider: talk to a locally running Ollama server over HTTP.

API shape per the official Ollama docs (https://docs.ollama.com/api/generate):
POST /api/generate with {"model", "prompt", "stream": false, "options": {...}}
returns one JSON object with "response", token counts, and durations
reported in nanoseconds.
"""

import time
from typing import Any

import httpx

from promptgress.providers.base import Provider, ProviderError, ProviderResponse


class OllamaProvider(Provider):
    """Provider backed by Ollama running on the same machine (free, local).

    Args:
        model: Ollama model name, e.g. ``"llama3.2:3b"``.
        params: Suite params (e.g. ``temperature``); sent as ``options``.
        base_url: Ollama server URL. Defaults to the standard local address.
        timeout: Per-request timeout in seconds. Generation can be slow
            on CPU, so this is generous by default.
        transport: Optional httpx transport. Tests pass an
            ``httpx.MockTransport`` here so no server/network is needed.
    """

    def __init__(
        self,
        model: str,
        params: dict[str, Any] | None = None,
        *,
        base_url: str = "http://localhost:11434",
        timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(model=model, params=params)
        if not base_url.strip():
            raise ValueError("base_url must not be empty")
        self.base_url: str = base_url.rstrip("/")
        self.timeout: float = timeout
        self._transport: httpx.AsyncBaseTransport | None = transport

    async def complete(self, prompt: str) -> ProviderResponse:
        """Generate a response for ``prompt`` via ``POST /api/generate``."""
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }
        if self.params:
            payload["options"] = dict(self.params)

        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=self._transport,
            ) as client:
                response = await client.post("/api/generate", json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Ollama request failed for model {self.model!r} "
                f"at {self.base_url}: {exc}"
            ) from exc
        elapsed_ms = (time.perf_counter() - started) * 1000

        if response.status_code != 200:
            detail = response.text[:500]
            raise ProviderError(
                f"Ollama returned HTTP {response.status_code} for model "
                f"{self.model!r}: {detail}"
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(
                f"Ollama returned invalid JSON for model {self.model!r}"
            ) from exc

        if not isinstance(data, dict) or not isinstance(data.get("response"), str):
            raise ProviderError(
                f"Ollama response for model {self.model!r} is missing "
                "the 'response' text field"
            )

        return ProviderResponse(
            text=data["response"],
            latency_ms=_latency_ms(data, elapsed_ms),
            tokens_in=_optional_int(data.get("prompt_eval_count")),
            tokens_out=_optional_int(data.get("eval_count")),
            cost=0.0,  # local inference: no per-token API charge
        )


def _optional_int(value: object) -> int | None:
    """Return ``value`` if it is a real int (not bool), else ``None``."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _latency_ms(data: dict[str, Any], elapsed_ms: float) -> float:
    """Server-reported ``total_duration`` (ns -> ms), else measured time."""
    total_duration = data.get("total_duration")
    if isinstance(total_duration, int | float) and not isinstance(total_duration, bool):
        return float(total_duration) / 1_000_000
    return elapsed_ms
