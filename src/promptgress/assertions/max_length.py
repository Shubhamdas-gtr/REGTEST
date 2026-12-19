"""max_length assertion: pass if the output is at most N characters."""

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.config import AssertionConfig
from promptgress.providers.base import Provider


class MaxLengthAssertion(Assertion):
    """Pass when ``len(output) <= value`` (value: non-negative int)."""

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        value = config.value
        # bool is a subclass of int (True == 1), so reject it explicitly.
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return AssertionResult(
                passed=False,
                detail="max_length assertion requires a non-negative integer 'value'",
            )
        length = len(output)
        if length <= value:
            return AssertionResult(
                passed=True,
                detail=f"output length {length} <= max_length {value}",
            )
        return AssertionResult(
            passed=False,
            detail=f"output length {length} > max_length {value}",
        )
