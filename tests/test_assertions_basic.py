"""Tests for the assertion base/registry and contains/not_contains."""

from dataclasses import FrozenInstanceError

import pytest

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.assertions.registry import (
    available_assertions,
    register_assertion,
    run_assertion,
)
from promptgress.config import AssertionConfig


def cfg(**kwargs: object) -> AssertionConfig:
    return AssertionConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_contains_passes_and_fails() -> None:
    result = await run_assertion("The cat sat.", cfg(type="contains", value="cat"))
    assert result.passed is True
    assert result.score is None
    assert "cat" in result.detail

    result = await run_assertion("The dog sat.", cfg(type="contains", value="cat"))
    assert result.passed is False
    assert "cat" in result.detail


@pytest.mark.asyncio
async def test_contains_is_case_sensitive() -> None:
    result = await run_assertion("The Cat sat.", cfg(type="contains", value="cat"))
    assert result.passed is False


@pytest.mark.asyncio
async def test_not_contains_passes_and_fails() -> None:
    passed = await run_assertion("The cat sat.", cfg(type="not_contains", value="dog"))
    assert passed.passed is True

    failed = await run_assertion("The cat sat.", cfg(type="not_contains", value="cat"))
    assert failed.passed is False
    assert "cat" in failed.detail


@pytest.mark.asyncio
async def test_contains_invalid_value_is_failed_result_not_exception() -> None:
    non_string = await run_assertion("The cat sat.", cfg(type="contains", value=123))
    assert non_string.passed is False
    assert "string" in non_string.detail

    empty = await run_assertion("The cat sat.", cfg(type="contains", value=""))
    assert empty.passed is False
    assert "non-empty" in empty.detail


@pytest.mark.asyncio
async def test_empty_output() -> None:
    assert (await run_assertion("", cfg(type="contains", value="cat"))).passed is False
    assert (
        await run_assertion("", cfg(type="not_contains", value="cat"))
    ).passed is True


def test_registry_lists_builtin_assertions() -> None:
    available = available_assertions()
    assert "contains" in available
    assert "not_contains" in available
    assert list(available) == sorted(available)


@pytest.mark.asyncio
async def test_unknown_assertion_lists_available() -> None:
    with pytest.raises(ValueError, match="Unknown assertion 'nope'.*contains"):
        await run_assertion("hi", cfg(type="nope"))


def test_duplicate_and_blank_registration_rejected() -> None:
    class DummyAssertion(Assertion):
        async def check(self, output: str, config: AssertionConfig) -> AssertionResult:
            return AssertionResult(passed=True)

    with pytest.raises(ValueError, match="already registered"):
        register_assertion("contains")(DummyAssertion)

    with pytest.raises(ValueError, match="must not be empty"):
        register_assertion("  ")


def test_result_is_immutable() -> None:
    result = AssertionResult(passed=True)
    with pytest.raises(FrozenInstanceError):
        result.passed = False  # type: ignore[misc]
