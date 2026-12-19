"""Tests for the llm_judge assertion (fake judge provider, offline)."""

import json

import pytest

from promptgress.assertions.registry import available_assertions, run_assertion
from promptgress.config import AssertionConfig, SuiteConfig
from promptgress.providers.base import Provider, ProviderError, ProviderResponse
from promptgress.runner import run_test_case


class FakeJudgeProvider(Provider):
    """Returns a canned judge response (or raises) and records prompts."""

    def __init__(
        self,
        response_text: str = '{"score": 0.9, "reason": "faithful"}',
        error: str | None = None,
    ) -> None:
        super().__init__(model="judge")
        self.response_text = response_text
        self.error = error
        self.prompts: list[str] = []

    async def complete(self, prompt: str) -> ProviderResponse:
        self.prompts.append(prompt)
        if self.error is not None:
            raise ProviderError(self.error)
        return ProviderResponse(text=self.response_text, latency_ms=0.0)


def cfg(**kwargs: object) -> AssertionConfig:
    return AssertionConfig(**kwargs)  # type: ignore[arg-type]


JUDGE_CFG = cfg(type="llm_judge", criteria="Faithful, no new facts.", threshold=0.7)


@pytest.mark.asyncio
async def test_judge_passes_above_default_threshold() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider()
    result = await LlmJudgeAssertion().check("The cat sat.", JUDGE_CFG, provider=judge)

    assert result.passed is True
    assert result.score == pytest.approx(0.9)
    assert "faithful" in result.detail
    assert judge.prompts[0].count("Faithful, no new facts.") == 1
    assert "The cat sat." in judge.prompts[0]


@pytest.mark.asyncio
async def test_judge_fails_below_threshold() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider('{"score": 0.4, "reason": "invents facts"}')

    result = await LlmJudgeAssertion().check("A dog ran.", JUDGE_CFG, provider=judge)

    assert result.passed is False
    assert result.score == pytest.approx(0.4)
    assert "invents facts" in result.detail


@pytest.mark.asyncio
async def test_judge_uses_default_threshold_when_omitted() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    config = cfg(type="llm_judge", criteria="Is it faithful?")
    judge = FakeJudgeProvider('{"score": 0.65, "reason": "mostly"}')

    result = await LlmJudgeAssertion().check("x", config, provider=judge)

    assert result.passed is False  # 0.65 < default 0.7
    assert "0.700" in result.detail


@pytest.mark.asyncio
@pytest.mark.parametrize("criteria", [None, "", "   "])
async def test_judge_requires_criteria(criteria: str | None) -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider()
    result = await LlmJudgeAssertion().check(
        "x", cfg(type="llm_judge", criteria=criteria), provider=judge
    )

    assert result.passed is False
    assert "criteria" in result.detail
    assert judge.prompts == []


@pytest.mark.asyncio
async def test_judge_requires_provider() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    result = await LlmJudgeAssertion().check("x", JUDGE_CFG, provider=None)

    assert result.passed is False
    assert "provider" in result.detail


@pytest.mark.asyncio
async def test_judge_unparseable_response_fails() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider("The answer is great!")

    result = await LlmJudgeAssertion().check("x", JUDGE_CFG, provider=judge)

    assert result.passed is False
    assert "unparseable" in result.detail


@pytest.mark.asyncio
async def test_judge_extracts_json_from_prose() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider(
        'Here is my verdict: {"score": 0.85, "reason": "solid"} hope that helps'
    )

    result = await LlmJudgeAssertion().check("x", JUDGE_CFG, provider=judge)

    assert result.passed is True
    assert result.score == pytest.approx(0.85)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"score": "high"},
        {"score": 1.5},
        {"score": -0.1},
        {"score": True},
    ],
)
async def test_judge_invalid_score_fails(payload: dict) -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider(json.dumps(payload))

    result = await LlmJudgeAssertion().check("x", JUDGE_CFG, provider=judge)

    assert result.passed is False
    assert "invalid score" in result.detail


@pytest.mark.asyncio
async def test_judge_provider_error_is_failed_result() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider(error="judge is down")

    result = await LlmJudgeAssertion().check("x", JUDGE_CFG, provider=judge)

    assert result.passed is False
    assert "provider failed" in result.detail
    assert "judge is down" in result.detail


@pytest.mark.asyncio
async def test_judge_missing_reason_still_passes() -> None:
    from promptgress.assertions.judge import LlmJudgeAssertion

    judge = FakeJudgeProvider('{"score": 1}')

    result = await LlmJudgeAssertion().check("x", JUDGE_CFG, provider=judge)

    assert result.passed is True
    assert result.score == pytest.approx(1.0)
    assert "no reason given" in result.detail


def test_registry_includes_llm_judge() -> None:
    assert "llm_judge" in available_assertions()


@pytest.mark.asyncio
async def test_registry_passes_provider_through() -> None:
    judge = FakeJudgeProvider()

    result = await run_assertion("output", JUDGE_CFG, provider=judge)

    assert result.passed is True
    assert len(judge.prompts) == 1


@pytest.mark.asyncio
async def test_simple_assertions_accept_and_ignore_provider() -> None:
    judge = FakeJudgeProvider()

    result = await run_assertion(
        "The cat sat.", cfg(type="contains", value="cat"), provider=judge
    )

    assert result.passed is True
    assert judge.prompts == []


@pytest.mark.asyncio
async def test_runner_supplies_its_provider_to_judge() -> None:
    suite = SuiteConfig.model_validate(
        {
            "name": "s",
            "provider": "mock/echo",
            "prompt": "Summarize: {text}",
            "tests": [
                {
                    "id": "t1",
                    "vars": {"text": "The cat sat."},
                    "assert": [
                        {
                            "type": "llm_judge",
                            "criteria": "Faithful.",
                            "threshold": 0.7,
                        }
                    ],
                }
            ],
        }
    )
    # The fake judge answers every call with a high score: call 1 is the
    # generation, call 2 is the judging of that generation.
    provider = FakeJudgeProvider('{"score": 0.95, "reason": "fine"}')

    result = await run_test_case(suite.tests[0], provider, suite.prompt or "")

    assert result.passed is True
    assert len(provider.prompts) == 2
    assert "Faithful." in provider.prompts[1]
