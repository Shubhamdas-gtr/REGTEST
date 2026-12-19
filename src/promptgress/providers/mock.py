"""MockProvider: a deterministic, offline fake provider for tests/CI."""

from promptgress.providers.base import Provider, ProviderResponse


class MockProvider(Provider):
    """Return the prompt itself as the response (the ``mock/echo`` model).

    Determinism is the whole point: no clock, no randomness, no network,
    no generation params affecting the output. Every call with the same
    prompt returns an equal response, on every machine, every run —
    which is what makes the test suite reproducible at zero cost.
    """

    async def complete(self, prompt: str) -> ProviderResponse:
        """Echo ``prompt`` back verbatim: zero latency/cost, unknown tokens."""
        return ProviderResponse(text=prompt, latency_ms=0.0, cost=0.0)
