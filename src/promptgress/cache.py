"""Response cache: reuse provider answers for identical requests.

Key = SHA-256 of a canonical JSON payload (rendered prompt, provider
class, model, params with sorted keys). Only the response *text* is
cached (the DB schema has no latency/token columns for cache rows),
so a hit reports ``latency_ms=0.0`` and unknown token counts.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

from promptgress.providers.base import Provider, ProviderResponse

if TYPE_CHECKING:
    # Type only: importing store at runtime would be circular
    # (store -> runner -> cache).
    from promptgress.store import ResultStore


def cache_key(*, prompt: str, provider: Provider) -> str:
    """Build the canonical cache key for one provider request.

    ``prompt`` is the *rendered* prompt (template + test vars), so
    different vars naturally produce different keys. Params are
    JSON-encoded with sorted keys, so dict ordering never matters.
    """
    provider_type = type(provider)
    payload: dict[str, Any] = {
        "prompt": prompt,
        "provider": f"{provider_type.__module__}.{provider_type.__qualname__}",
        "model": provider.model,
        "params": provider.params,
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ResponseCache:
    """Get/put provider responses in the store's ``cache`` table."""

    def __init__(self, store: ResultStore) -> None:
        self._store: ResultStore = store

    def get(self, key: str) -> ProviderResponse | None:
        """Return the cached response for ``key``, or None on a miss."""
        text = self._store.get_cached_response(key)
        if text is None:
            return None
        # A cache hit makes no provider call, so it costs nothing now.
        return ProviderResponse(text=text, latency_ms=0.0, cost=0.0)

    def put(self, key: str, response: ProviderResponse) -> None:
        """Store ``response``'s text under ``key`` (replacing any old entry)."""
        self._store.put_cached_response(key, response.text)
