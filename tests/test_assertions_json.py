"""Tests for the json_valid and json_schema assertions."""

import pytest

from promptgress.assertions.registry import available_assertions, run_assertion
from promptgress.config import AssertionConfig

SCHEMA = {"type": "object", "required": ["summary"]}


def cfg(**kwargs: object) -> AssertionConfig:
    return AssertionConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_json_valid_passes_for_any_json_value() -> None:
    for output in ('{"summary": "hi"}', "[1, 2, 3]", '"text"', "123", "null"):
        result = await run_assertion(output, cfg(type="json_valid"))
        assert result.passed is True, output


@pytest.mark.asyncio
async def test_json_valid_fails_for_non_json() -> None:
    for output in ("", "{not json", "hello", "{'single': 'quotes'}"):
        result = await run_assertion(output, cfg(type="json_valid"))
        assert result.passed is False, output
        assert "not valid JSON" in result.detail


@pytest.mark.asyncio
async def test_json_schema_passes_when_output_matches() -> None:
    result = await run_assertion(
        '{"summary": "A cat sat."}',
        cfg(type="json_schema", schema=SCHEMA),
    )
    assert result.passed is True


@pytest.mark.asyncio
async def test_json_schema_fails_on_missing_required_property() -> None:
    result = await run_assertion(
        '{"name": "x"}',
        cfg(type="json_schema", schema=SCHEMA),
    )
    assert result.passed is False
    assert "summary" in result.detail


@pytest.mark.asyncio
async def test_json_schema_fails_on_type_mismatch() -> None:
    result = await run_assertion(
        '["not", "an", "object"]',
        cfg(type="json_schema", schema=SCHEMA),
    )
    assert result.passed is False
    assert "schema" in result.detail.lower()


@pytest.mark.asyncio
async def test_json_schema_fails_when_output_is_not_json() -> None:
    result = await run_assertion(
        "not json at all",
        cfg(type="json_schema", schema=SCHEMA),
    )
    assert result.passed is False
    assert "not valid JSON" in result.detail


@pytest.mark.asyncio
async def test_json_schema_without_schema_is_failed_result() -> None:
    result = await run_assertion('{"summary": "hi"}', cfg(type="json_schema"))
    assert result.passed is False
    assert "schema" in result.detail.lower()


@pytest.mark.asyncio
async def test_invalid_schema_is_failed_result() -> None:
    result = await run_assertion(
        '{"summary": "hi"}',
        cfg(type="json_schema", schema={"type": "nope-not-a-type"}),
    )
    assert result.passed is False
    assert "invalid JSON Schema" in result.detail


def test_registry_includes_json_assertions() -> None:
    available = available_assertions()
    assert "json_valid" in available
    assert "json_schema" in available
