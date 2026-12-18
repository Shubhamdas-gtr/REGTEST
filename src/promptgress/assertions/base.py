"""The Assertion contract every check (contains, regex, ...) must satisfy."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from promptgress.config import AssertionConfig


@dataclass(frozen=True)
class AssertionResult:
    """Outcome of one assertion: pass/fail, optional score, human detail.

    ``score`` is ``None`` for plain deterministic checks and reserved
    for scored checks (similarity, llm_judge) in M4. ``detail`` explains
    the outcome in one short, user-readable sentence.
    """

    passed: bool
    score: float | None = None
    detail: str = ""


class Assertion(ABC):
    """Abstract base class for assertions. Subclasses implement check().

    Stateless by design: configuration (value, threshold, ...) arrives
    per call via ``AssertionConfig``, so instances can be created
    cheaply by the registry. ``check`` is async to match providers —
    the llm_judge assertion (M4) needs to call a model.
    """

    @abstractmethod
    async def check(self, output: str, config: AssertionConfig) -> AssertionResult:
        """Check one provider ``output`` against one assertion config.

        Args:
            output: The text the provider returned for a test case.
            config: The assertion as written in the suite YAML.

        Returns:
            Passed/failed with an optional 0-1 score and a detail message.
            A malformed config (e.g. wrong ``value`` type) is reported as
            a failed result with an explanatory detail, not an exception.
        """
        raise NotImplementedError
