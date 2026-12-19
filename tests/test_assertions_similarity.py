"""Tests for the similarity assertion (fake embedder, offline)."""

import math

import pytest

import promptgress.assertions.similarity as similarity_module
from promptgress.assertions.registry import available_assertions, run_assertion
from promptgress.assertions.similarity import SimilarityAssertion
from promptgress.config import AssertionConfig


class FakeEmbedder:
    """Returns fixed vectors by text and records every call."""

    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors
        self.calls: list[list[str]] = []

    def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self.vectors[text] for text in texts]


def cfg(**kwargs: object) -> AssertionConfig:
    return AssertionConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_identical_vectors_pass_with_score_one() -> None:
    embedder = FakeEmbedder({"the cat sat": [1.0, 0.0], "cat on a mat": [1.0, 0.0]})
    assertion = SimilarityAssertion(embedder=embedder)

    result = await assertion.check(
        "the cat sat", cfg(type="similarity", value="cat on a mat")
    )

    assert result.passed is True
    assert result.score == pytest.approx(1.0)
    assert embedder.calls == [["the cat sat", "cat on a mat"]]  # [output, expected]


@pytest.mark.asyncio
async def test_orthogonal_vectors_score_zero_and_fail() -> None:
    embedder = FakeEmbedder({"apples": [1.0, 0.0], "quantum physics": [0.0, 1.0]})
    assertion = SimilarityAssertion(embedder=embedder)

    result = await assertion.check(
        "apples", cfg(type="similarity", value="quantum physics", threshold=0.8)
    )

    assert result.passed is False
    assert result.score == pytest.approx(0.0)
    assert "0.000" in result.detail


@pytest.mark.asyncio
async def test_threshold_boundary_and_custom_threshold() -> None:
    # cos([1,0], [4,3]) = 4/5 = 0.8 exactly: passes the 0.8 default.
    embedder = FakeEmbedder({"out": [1.0, 0.0], "expected": [4.0, 3.0]})
    assertion = SimilarityAssertion(embedder=embedder)

    at_default = await assertion.check("out", cfg(type="similarity", value="expected"))
    assert at_default.passed is True
    assert "0.800" in at_default.detail  # default threshold is reported

    # cos = 0.6: fails 0.8, passes an explicit 0.5.
    embedder.vectors["expected"] = [3.0, 4.0]
    assert (
        await assertion.check("out", cfg(type="similarity", value="expected"))
    ).passed is False
    assert (
        await assertion.check(
            "out", cfg(type="similarity", value="expected", threshold=0.5)
        )
    ).passed is True


@pytest.mark.asyncio
async def test_negative_cosine_clamps_score_to_zero() -> None:
    embedder = FakeEmbedder({"out": [1.0, 0.0], "opposite": [-1.0, 0.0]})
    assertion = SimilarityAssertion(embedder=embedder)

    result = await assertion.check(
        "out", cfg(type="similarity", value="opposite", threshold=0.0)
    )

    assert result.passed is False
    assert result.score == 0.0


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [123, "", None])
async def test_invalid_value_is_failed_result(value: object) -> None:
    assertion = SimilarityAssertion(embedder=FakeEmbedder({}))

    result = await assertion.check("out", cfg(type="similarity", value=value))

    assert result.passed is False
    assert "non-empty string" in result.detail


@pytest.mark.asyncio
async def test_embedder_failure_is_failed_result() -> None:
    def broken_embedder(texts: list[str]) -> list[list[float]]:
        raise RuntimeError("install promptgress[similarity]")

    assertion = SimilarityAssertion(embedder=broken_embedder)
    result = await assertion.check("out", cfg(type="similarity", value="expected"))

    assert result.passed is False
    assert "install promptgress[similarity]" in result.detail


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "vectors",
    [
        {"out": [0.0, 0.0], "expected": [1.0, 0.0]},  # zero vector
        {"out": [1.0, 0.0], "expected": [1.0]},  # dimension mismatch
        {"out": [math.inf, 0.0], "expected": [1.0, 0.0]},  # non-finite
    ],
)
async def test_unusable_vectors_are_failed_results(
    vectors: dict[str, list[float]],
) -> None:
    assertion = SimilarityAssertion(embedder=FakeEmbedder(vectors))

    result = await assertion.check("out", cfg(type="similarity", value="expected"))

    assert result.passed is False


def test_registry_includes_similarity() -> None:
    assert "similarity" in available_assertions()


@pytest.mark.asyncio
async def test_registry_run_assertion_uses_default_embedder_hook(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeEmbedder({"hello world": [1.0, 2.0], "hello": [1.0, 2.0]})
    monkeypatch.setattr(similarity_module, "_default_embedder", fake)

    result = await run_assertion("hello world", cfg(type="similarity", value="hello"))

    assert result.passed is True
    assert result.score == pytest.approx(1.0)
