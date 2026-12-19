"""llm_judge assertion: ask a model to grade the output against criteria.

The judge prompt asks for a strict JSON reply (``{"score": …, "reason": …}``);
parsing tolerates surrounding prose by scanning for the first JSON
object. The provider used is the suite's own provider (passed through
by the runner), so judge quality follows the configured model.
"""

import json
import math
from typing import Any

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.config import AssertionConfig
from promptgress.providers.base import Provider, ProviderError

_DEFAULT_THRESHOLD = 0.7


def _extract_json_object(text: str) -> dict[str, Any] | None:
    """Return the first JSON object found in ``text``, or None."""
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            parsed, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        return parsed if isinstance(parsed, dict) else None
    return None


class LlmJudgeAssertion(Assertion):
    """Pass when the judge model's score for the output >= threshold.

    ``criteria`` (required) describes what good looks like;
    ``threshold`` defaults to 0.7.
    """

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        criteria = config.criteria
        if not isinstance(criteria, str) or not criteria.strip():
            return AssertionResult(
                passed=False,
                detail="llm_judge assertion requires non-empty 'criteria'",
            )
        if provider is None:
            return AssertionResult(
                passed=False,
                detail="llm_judge assertion requires a provider to judge with",
            )
        threshold = (
            config.threshold if config.threshold is not None else _DEFAULT_THRESHOLD
        )

        prompt = (
            "You are grading an AI output.\n\n"
            f"Criteria: {criteria}\n\n"
            f"Output:\n{output}\n\n"
            "Respond with JSON only, in exactly this shape: "
            '{"score": <number between 0 and 1>, '
            '"reason": "<one short reason>"}'
        )
        try:
            response = await provider.complete(prompt)
        except ProviderError as exc:
            return AssertionResult(
                passed=False, detail=f"llm_judge provider failed: {exc}"
            )

        parsed = _extract_json_object(response.text)
        if parsed is None:
            return AssertionResult(
                passed=False,
                detail="llm_judge returned unparseable response "
                f"(expected JSON with score/reason): {response.text[:120]!r}",
            )

        raw_score = parsed.get("score")
        if (
            not isinstance(raw_score, int | float)
            or isinstance(raw_score, bool)
            or not math.isfinite(float(raw_score))
            or not 0.0 <= float(raw_score) <= 1.0
        ):
            return AssertionResult(
                passed=False,
                detail="llm_judge returned invalid score "
                f"{raw_score!r}: expected a number between 0 and 1",
            )
        score = float(raw_score)

        reason_value = parsed.get("reason")
        reason = (
            str(reason_value).strip()
            if isinstance(reason_value, str) and reason_value.strip()
            else "no reason given"
        )

        if score >= threshold:
            return AssertionResult(
                passed=True,
                score=score,
                detail=f"llm_judge score {score:.3f} >= threshold "
                f"{threshold:.3f}: {reason}",
            )
        return AssertionResult(
            passed=False,
            score=score,
            detail=f"llm_judge score {score:.3f} < threshold {threshold:.3f}: {reason}",
        )
