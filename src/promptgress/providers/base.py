"""The Provider contract every adapter (mock, Ollama, ...) must satisfy."""

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


class ProviderError(RuntimeError):
    """A provider call failed (network, HTTP status, or bad response).

    The runner/CLI catches this one type for exit code 3, instead of
    leaking httpx exceptions or raw HTTP details to the user.
    """


@dataclass(frozen=True)
class ProviderResponse:
    """One model response: the text plus how it was produced.

    ``tokens_in`` / ``tokens_out`` are ``None`` when a provider cannot
    report them (common for local models); callers must not assume 0.
    ``cost`` is the provider-reported price in the provider's billing
    currency (USD in this codebase), or ``None`` when unknown — a
    total built from partial costs would be misleading, so callers
    propagate ``None`` instead.
    Frozen so a response stored/cached later cannot be mutated by accident.
    """

    text: str
    latency_ms: float
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost: float | None = None

    def __post_init__(self) -> None:
        if self.cost is not None and (not math.isfinite(self.cost) or self.cost < 0):
            raise ValueError(f"cost must be finite and >= 0, got {self.cost!r}")


class Provider(ABC):
    """Abstract base class for provider adapters.

    Subclasses implement :meth:`complete`. Everything is ``async``
    because real providers do network I/O (via ``httpx.AsyncClient``),
    and the runner (M2) will call many providers concurrently.
    """

    def __init__(self, model: str, params: dict[str, Any] | None = None) -> None:
        """Store the target model and generation params for this provider.

        Args:
            model: Model name, e.g. ``"echo"`` or ``"llama3.2:3b"``.
            params: Provider params from the suite (e.g. temperature).
                Copied so later mutation of the caller's dict cannot
                silently change this provider's behaviour.
        """
        if not model.strip():
            raise ValueError("model must not be empty")
        self.model: str = model
        self.params: dict[str, Any] = dict(params) if params else {}

    @abstractmethod
    async def complete(self, prompt: str) -> ProviderResponse:
        """Send one rendered prompt to the model and return the response.

        Args:
            prompt: The fully rendered prompt (``{text}`` already filled in
                by the runner).

        Returns:
            The model's text with latency and token counts where known.
        """
        raise NotImplementedError
