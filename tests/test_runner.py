"""Tests for runner prompt resolution/rendering and single-case execution."""

from pathlib import Path

import pytest

from promptgress.config import SuiteConfig
from promptgress.providers.base import Provider, ProviderError, ProviderResponse
from promptgress.providers.mock import MockProvider
from promptgress.runner import (
    RunnerError,
    render_prompt,
    resolve_prompt,
    run_test_case,
)


def make_suite(**overrides: object) -> SuiteConfig:
    data: dict = {
        "name": "summarizer",
        "provider": "mock/echo",
        "prompt": "Summarize: {text}",
        "tests": [
            {
                "id": "t1",
                "vars": {"text": "The cat sat."},
                "assert": [{"type": "contains", "value": "cat"}],
            }
        ],
    }
    data.update(overrides)
    return SuiteConfig.model_validate(data)


class BrokenProvider(Provider):
    """Always fails, to prove provider errors propagate out of a case."""

    async def complete(self, prompt: str) -> ProviderResponse:
        raise ProviderError("provider is down")


def test_resolve_prompt_inline() -> None:
    suite = make_suite()
    assert resolve_prompt(suite, Path("anywhere")) == "Summarize: {text}"


def test_resolve_prompt_file_relative_to_suite_dir(tmp_path: Path) -> None:
    prompt_file = tmp_path / "prompts" / "summarize.txt"
    prompt_file.parent.mkdir()
    prompt_file.write_text("File prompt: {text}", encoding="utf-8")
    suite = make_suite(prompt=None, prompt_file="prompts/summarize.txt")

    assert resolve_prompt(suite, tmp_path) == "File prompt: {text}"


def test_resolve_prompt_file_absolute_path(tmp_path: Path) -> None:
    prompt_file = tmp_path / "abs.txt"
    prompt_file.write_text("Absolute prompt", encoding="utf-8")
    suite = make_suite(prompt=None, prompt_file=str(prompt_file))

    assert resolve_prompt(suite, Path("somewhere-else")) == "Absolute prompt"


def test_resolve_missing_prompt_file_is_runner_error(tmp_path: Path) -> None:
    suite = make_suite(prompt=None, prompt_file="prompts/missing.txt")

    with pytest.raises(RunnerError, match="Prompt file not found"):
        resolve_prompt(suite, tmp_path)


def test_render_prompt_substitutes_and_ignores_extra_vars() -> None:
    rendered = render_prompt(
        "{greeting}, {name} ({n} times)",
        {"greeting": "Hello", "name": "Ada", "n": 3, "unused": "x"},
    )
    assert rendered == "Hello, Ada (3 times)"


def test_render_prompt_missing_variable_is_runner_error() -> None:
    with pytest.raises(RunnerError, match="Missing variable 'text'"):
        render_prompt("Summarize: {text}", {})


def test_render_prompt_invalid_template_is_runner_error() -> None:
    with pytest.raises(RunnerError, match="Invalid prompt template"):
        render_prompt("Summarize: {", {"text": "x"})


def test_render_prompt_escaped_braces_are_literal() -> None:
    assert render_prompt("{{literal}} {text}", {"text": "hi"}) == "{literal} hi"


@pytest.mark.asyncio
async def test_run_test_case_end_to_end_with_mock() -> None:
    suite = make_suite()
    result = await run_test_case(
        suite.tests[0], MockProvider(model="echo"), suite.prompt or ""
    )

    assert result.test_id == "t1"
    assert result.output == "Summarize: The cat sat."
    assert result.passed is True
    assert result.latency_ms == 0.0
    assert result.cost == 0.0
    assert result.tokens_in is None
    assert result.cached is False
    assert len(result.assertion_results) == 1
    config, assertion_result = result.assertion_results[0]
    assert config.type == "contains"
    assert assertion_result.passed is True


@pytest.mark.asyncio
async def test_run_test_case_fails_if_any_assertion_fails() -> None:
    suite = make_suite(
        tests=[
            {
                "id": "t1",
                "vars": {"text": "The cat sat."},
                "assert": [
                    {"type": "contains", "value": "cat"},
                    {"type": "contains", "value": "dog"},
                ],
            }
        ]
    )
    result = await run_test_case(
        suite.tests[0], MockProvider(model="echo"), suite.prompt or ""
    )

    assert result.passed is False
    assert [r.passed for _, r in result.assertion_results] == [True, False]


@pytest.mark.asyncio
async def test_run_test_case_missing_variable_is_runner_error() -> None:
    suite = make_suite(
        tests=[
            {
                "id": "t1",
                "vars": {},
                "assert": [{"type": "contains", "value": "cat"}],
            }
        ]
    )
    with pytest.raises(RunnerError, match="Missing variable 'text'"):
        await run_test_case(
            suite.tests[0], MockProvider(model="echo"), suite.prompt or ""
        )


@pytest.mark.asyncio
async def test_run_test_case_unknown_assertion_is_runner_error() -> None:
    suite = make_suite(
        tests=[
            {
                "id": "t1",
                "vars": {"text": "The cat sat."},
                "assert": [{"type": "nope"}],
            }
        ]
    )
    with pytest.raises(RunnerError, match="Unknown assertion 'nope'"):
        await run_test_case(
            suite.tests[0], MockProvider(model="echo"), suite.prompt or ""
        )


@pytest.mark.asyncio
async def test_run_test_case_provider_error_propagates() -> None:
    suite = make_suite()
    with pytest.raises(ProviderError, match="provider is down"):
        await run_test_case(
            suite.tests[0], BrokenProvider(model="broken"), suite.prompt or ""
        )
