"""Tests for the Pydantic suite config models (deterministic, offline)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from promptgress.config import SuiteConfig


def valid_suite() -> dict:
    return {
        "name": "summarizer",
        "provider": "mock/echo",
        "prompt": "Summarize in one sentence: {text}",
        "tests": [
            {
                "id": "short-sentence",
                "vars": {"text": "The cat sat on the mat."},
                "assert": [
                    {"type": "contains", "value": "cat"},
                    {"type": "max_length", "value": 120},
                ],
            },
            {
                "id": "json-output",
                "vars": {"text": "Some text."},
                "assert": [
                    {
                        "type": "json_schema",
                        "schema": {"type": "object", "required": ["summary"]},
                    },
                    {
                        "type": "llm_judge",
                        "criteria": "Faithful, no new facts.",
                        "threshold": 0.7,
                    },
                ],
            },
        ],
    }


def test_valid_suite_parses() -> None:
    suite = SuiteConfig.model_validate(valid_suite())

    assert suite.name == "summarizer"
    assert suite.provider_name == "mock"
    assert suite.model_name == "echo"
    assert suite.params == {}
    assert suite.prompt is not None and "{text}" in suite.prompt
    assert suite.prompt_file is None

    first = suite.tests[0]
    assert first.id == "short-sentence"
    assert first.vars == {"text": "The cat sat on the mat."}
    assert first.assert_[0].type == "contains"
    assert first.assert_[0].value == "cat"
    assert first.assert_[1].value == 120


def test_json_schema_assertion_schema_field() -> None:
    suite = SuiteConfig.model_validate(valid_suite())
    schema_assertion = suite.tests[1].assert_[0]

    assert schema_assertion.schema_ == {
        "type": "object",
        "required": ["summary"],
    }


def test_prompt_file_alone_is_valid() -> None:
    data = valid_suite()
    del data["prompt"]
    data["prompt_file"] = "prompts/summarize.txt"

    suite = SuiteConfig.model_validate(data)

    assert suite.prompt is None
    assert suite.prompt_file == Path("prompts/summarize.txt")


def test_both_prompt_and_prompt_file_rejected() -> None:
    data = valid_suite()
    data["prompt_file"] = "prompts/summarize.txt"

    with pytest.raises(ValidationError):
        SuiteConfig.model_validate(data)


def test_neither_prompt_nor_prompt_file_rejected() -> None:
    data = valid_suite()
    del data["prompt"]

    with pytest.raises(ValidationError):
        SuiteConfig.model_validate(data)


def test_provider_without_slash_rejected() -> None:
    data = valid_suite()
    data["provider"] = "mockecho"

    with pytest.raises(ValidationError):
        SuiteConfig.model_validate(data)


def test_duplicate_test_ids_rejected() -> None:
    data = valid_suite()
    data["tests"][1]["id"] = "short-sentence"

    with pytest.raises(ValidationError):
        SuiteConfig.model_validate(data)


def test_unknown_top_level_field_rejected() -> None:
    data = valid_suite()
    data["prompts"] = "typo!"

    with pytest.raises(ValidationError):
        SuiteConfig.model_validate(data)


def test_threshold_out_of_range_rejected() -> None:
    data = valid_suite()
    data["tests"][1]["assert"][1]["threshold"] = 1.5

    with pytest.raises(ValidationError):
        SuiteConfig.model_validate(data)
