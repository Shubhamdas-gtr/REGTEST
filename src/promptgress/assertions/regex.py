"""regex assertion: pass if the pattern matches anywhere in the output."""

import re

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.config import AssertionConfig
from promptgress.providers.base import Provider


class RegexAssertion(Assertion):
    """Pass if ``re.search(pattern, output)`` finds a match (case-sensitive)."""

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        pattern = config.value
        if not isinstance(pattern, str) or not pattern:
            return AssertionResult(
                passed=False,
                detail="regex assertion requires a non-empty string 'value'",
            )
        try:
            matched = re.search(pattern, output) is not None
        except re.error as exc:
            return AssertionResult(
                passed=False,
                detail=f"invalid regex pattern {pattern!r}: {exc}",
            )
        if matched:
            return AssertionResult(
                passed=True, detail=f"output matches pattern {pattern!r}"
            )
        return AssertionResult(
            passed=False, detail=f"output does not match pattern {pattern!r}"
        )
