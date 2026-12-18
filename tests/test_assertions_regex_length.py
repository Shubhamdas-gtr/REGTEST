"""Tests for the regex and max_length assertions."""

import pytest

from promptgress.assertions.registry import available_assertions, run_assertion
from promptgress.config import AssertionConfig


def cfg(**kwargs: object) -> AssertionConfig:
    return AssertionConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_regex_passes_on_match_and_fails_cleanly() -> None:
    matched = await run_assertion("The cat sat.", cfg(type="regex", value=r"c.t"))
    assert matched.passed is True

    unmatched = await run_assertion("The dog sat.", cfg(type="regex", value=r"c.t"))
    assert unmatched.passed is False


@pytest.mark.asyncio
async def test_regex_uses_search_not_fullmatch() -> None:
    # Pattern only needs to match somewhere inside the output.
    result = await run_assertion("abc123def", cfg(type="regex", value=r"\d+"))
    assert result.passed is True


@pytest.mark.asyncio
async def test_regex_is_case_sensitive_by_default() -> None:
    result = await run_assertion("cat", cfg(type="regex", value="CAT"))
    assert result.passed is False


@pytest.mark.asyncio
async def test_regex_invalid_pattern_is_failed_result() -> None:
    result = await run_assertion("anything", cfg(type="regex", value="["))
    assert result.passed is False
    assert "invalid regex" in result.detail


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [123, "", None])
async def test_regex_invalid_value_is_failed_result(value: object) -> None:
    result = await run_assertion("anything", cfg(type="regex", value=value))
    assert result.passed is False
    assert "non-empty string" in result.detail


@pytest.mark.asyncio
async def test_max_length_passes_at_boundary_and_fails_over() -> None:
    at_limit = await run_assertion("12345", cfg(type="max_length", value=5))
    assert at_limit.passed is True
    assert "5" in at_limit.detail

    over_limit = await run_assertion("123456", cfg(type="max_length", value=5))
    assert over_limit.passed is False
    assert "6" in over_limit.detail


@pytest.mark.asyncio
async def test_max_length_zero_allows_only_empty_output() -> None:
    assert (await run_assertion("", cfg(type="max_length", value=0))).passed is True
    assert (await run_assertion("x", cfg(type="max_length", value=0))).passed is False


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [-1, "120", 12.5, True, None])
async def test_max_length_invalid_value_is_failed_result(
    value: object,
) -> None:
    # True must be rejected even though bool is a subclass of int in Python.
    result = await run_assertion("hello", cfg(type="max_length", value=value))
    assert result.passed is False
    assert "non-negative integer" in result.detail


def test_registry_includes_regex_and_max_length() -> None:
    available = available_assertions()
    assert "regex" in available
    assert "max_length" in available
