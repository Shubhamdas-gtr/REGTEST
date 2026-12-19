"""Assertion registry: map an assertion name (``contains``) to a class.

Mirrors the provider registry: this module imports the concrete
assertions and registers them explicitly; assertion modules only
import the base class (one-way dependency, no circular imports).
"""

from collections.abc import Callable

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.assertions.contains import ContainsAssertion, NotContainsAssertion
from promptgress.assertions.json_schema import JsonSchemaAssertion, JsonValidAssertion
from promptgress.assertions.judge import LlmJudgeAssertion
from promptgress.assertions.max_length import MaxLengthAssertion
from promptgress.assertions.regex import RegexAssertion
from promptgress.assertions.similarity import SimilarityAssertion
from promptgress.config import AssertionConfig
from promptgress.providers.base import Provider

_ASSERTION_TYPES: dict[str, type[Assertion]] = {}


def register_assertion(
    name: str,
) -> Callable[[type[Assertion]], type[Assertion]]:
    """Register an assertion class under ``name`` (usable as a decorator).

    Raises:
        ValueError: If ``name`` is blank or already registered.
    """
    if not name.strip():
        raise ValueError("assertion name must not be empty")

    def decorator(assertion_cls: type[Assertion]) -> type[Assertion]:
        if name in _ASSERTION_TYPES:
            raise ValueError(f"assertion {name!r} is already registered")
        _ASSERTION_TYPES[name] = assertion_cls
        return assertion_cls

    return decorator


# Built-in assertions (explicit registration, as with providers).
register_assertion("contains")(ContainsAssertion)
register_assertion("not_contains")(NotContainsAssertion)
register_assertion("regex")(RegexAssertion)
register_assertion("max_length")(MaxLengthAssertion)
register_assertion("json_valid")(JsonValidAssertion)
register_assertion("json_schema")(JsonSchemaAssertion)
register_assertion("similarity")(SimilarityAssertion)
register_assertion("llm_judge")(LlmJudgeAssertion)


def available_assertions() -> tuple[str, ...]:
    """Return the registered assertion names, sorted."""
    return tuple(sorted(_ASSERTION_TYPES))


def get_assertion_class(name: str) -> type[Assertion]:
    """Return the assertion class registered under ``name``.

    Raises:
        ValueError: If no assertion is registered under ``name``.
    """
    try:
        return _ASSERTION_TYPES[name]
    except KeyError:
        raise ValueError(
            f"Unknown assertion {name!r}. "
            f"Available assertions: {', '.join(available_assertions())}"
        ) from None


async def run_assertion(
    output: str,
    config: AssertionConfig,
    provider: Provider | None = None,
) -> AssertionResult:
    """Run the assertion named by ``config.type`` on one output.

    ``provider`` is passed through to assertions that need a model
    (llm_judge); deterministic assertions ignore it.
    """
    assertion_cls = get_assertion_class(config.type)
    return await assertion_cls().check(output, config, provider=provider)
