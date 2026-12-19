"""similarity assertion: embedding cosine similarity against expected text.

The production embedder is ``sentence-transformers`` (the optional
``similarity`` extra), imported lazily and its model downloaded on
first use — so importing this module, and the whole test suite, never
needs the extra installed. Tests inject a fake embedder instead.
"""

import math
from collections.abc import Callable, Sequence
from typing import Any

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.config import AssertionConfig
from promptgress.providers.base import Provider

#: Callable mapping texts to one embedding vector per text.
Embedder = Callable[[list[str]], list[Sequence[float]]]

_DEFAULT_THRESHOLD = 0.8
_MODEL_NAME = "all-MiniLM-L6-v2"
_MODEL: Any = None


def _load_model() -> Any:
    """Load (once) the default embedding model, importing lazily."""
    global _MODEL
    if _MODEL is None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "similarity assertion requires the 'similarity' extra: "
                "pip install promptgress[similarity]"
            ) from exc
        _MODEL = SentenceTransformer(_MODEL_NAME)
    return _MODEL


def _default_embedder(texts: list[str]) -> list[Sequence[float]]:
    """Embed texts with the default sentence-transformers model."""
    vectors = _load_model().encode(texts)
    return [vector.tolist() for vector in vectors]


def _cosine(first: Sequence[float], second: Sequence[float]) -> float | None:
    """Cosine similarity, or None for unusable vectors."""
    if not first or len(first) != len(second):
        return None
    try:
        a = [float(value) for value in first]
        b = [float(value) for value in second]
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(value) for value in [*a, *b]):
        return None
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return None
    return dot / (norm_a * norm_b)


class SimilarityAssertion(Assertion):
    """Pass when cosine(output, expected) >= threshold (default 0.8).

    ``value`` is the expected text; ``threshold`` (0-1) is how similar
    the output must be to it. The result score is the cosine clamped
    to the 0-1 range the reporting layer expects.
    """

    def __init__(self, embedder: Embedder | None = None) -> None:
        self._embedder: Embedder = embedder or _default_embedder

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        expected = config.value
        if not isinstance(expected, str) or not expected:
            return AssertionResult(
                passed=False,
                detail="similarity assertion requires a non-empty string "
                "'value' (expected text)",
            )
        threshold = (
            config.threshold if config.threshold is not None else _DEFAULT_THRESHOLD
        )

        try:
            vectors = self._embedder([output, expected])
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            # Missing extra, model load/download, or cache-write failures.
            return AssertionResult(
                passed=False, detail=f"similarity embedding failed: {exc}"
            )

        if len(vectors) != 2:
            return AssertionResult(
                passed=False,
                detail="similarity embedding produced an unexpected number of vectors",
            )
        cosine = _cosine(vectors[0], vectors[1])
        if cosine is None:
            return AssertionResult(
                passed=False,
                detail="similarity embedding produced unusable vectors",
            )

        score = max(0.0, min(1.0, cosine))
        if cosine >= threshold:
            return AssertionResult(
                passed=True,
                score=score,
                detail=f"similarity {cosine:.3f} >= threshold {threshold:.3f}",
            )
        return AssertionResult(
            passed=False,
            score=score,
            detail=f"similarity {cosine:.3f} < threshold {threshold:.3f}",
        )
