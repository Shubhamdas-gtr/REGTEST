"""contains / not_contains assertions: substring presence checks."""

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.config import AssertionConfig
from promptgress.providers.base import Provider


def _expected_value(config: AssertionConfig, name: str) -> str | None:
    """Return the required non-empty string value, or None if invalid."""
    value = config.value
    if not isinstance(value, str) or not value:
        return None
    return value


class ContainsAssertion(Assertion):
    """Pass if the output contains the exact (case-sensitive) substring."""

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        expected = _expected_value(config, "contains")
        if expected is None:
            return AssertionResult(
                passed=False,
                detail="contains assertion requires a non-empty string 'value'",
            )
        if expected in output:
            return AssertionResult(passed=True, detail=f"output contains {expected!r}")
        return AssertionResult(
            passed=False, detail=f"output does not contain {expected!r}"
        )


class NotContainsAssertion(Assertion):
    """Pass if the output does NOT contain the exact substring."""

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        expected = _expected_value(config, "not_contains")
        if expected is None:
            return AssertionResult(
                passed=False,
                detail="not_contains assertion requires a non-empty string 'value'",
            )
        if expected not in output:
            return AssertionResult(
                passed=True, detail=f"output does not contain {expected!r}"
            )
        return AssertionResult(
            passed=False, detail=f"output contains forbidden {expected!r}"
        )
