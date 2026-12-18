"""Runner: execute one suite test case (prompt -> provider -> assertions).

Concurrency across cases (run_suite, asyncio.Semaphore) arrives in
step 4b; this module is the single-case core it will compose.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from promptgress.assertions.base import AssertionResult
from promptgress.assertions.registry import run_assertion
from promptgress.config import AssertionConfig, SuiteConfig, TestCaseConfig
from promptgress.providers.base import Provider


class RunnerError(RuntimeError):
    """A prompt/config problem prevents a case from running.

    Distinct from ProviderError: RunnerError means our own inputs are
    wrong (missing variable, missing prompt file, unknown assertion),
    which the CLI maps to exit code 2; ProviderError means the model
    call failed, mapped to exit code 3.
    """


@dataclass(frozen=True)
class TestCaseResult:
    """Everything known about one executed test case.

    ``assertion_results`` keeps each (config, result) pair in suite
    order so reporters can show exactly which check failed, and why.
    ``cached`` is always False here; the response cache is M3.
    """

    test_id: str
    output: str
    passed: bool
    assertion_results: list[tuple[AssertionConfig, AssertionResult]]
    latency_ms: float
    tokens_in: int | None = None
    tokens_out: int | None = None
    cached: bool = False


def resolve_prompt(suite: SuiteConfig, suite_dir: Path) -> str:
    """Return the suite's prompt template text.

    Inline ``prompt`` wins as-is; ``prompt_file`` is read relative to
    ``suite_dir`` (the directory containing the suite YAML) unless it
    is already an absolute path.

    Raises:
        RunnerError: If the prompt file is missing or unreadable.
    """
    if suite.prompt is not None:
        return suite.prompt
    if suite.prompt_file is None:  # pragma: no cover - config forbids this
        raise RunnerError("suite has neither 'prompt' nor 'prompt_file' (config bug)")

    path = suite.prompt_file
    if not path.is_absolute():
        path = Path(suite_dir) / path
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise RunnerError(f"Prompt file not found: {path}") from exc
    except OSError as exc:
        raise RunnerError(f"Could not read prompt file {path}: {exc}") from exc


def render_prompt(template: str, variables: Mapping[str, Any]) -> str:
    """Substitute ``{var}`` placeholders in ``template`` from ``variables``.

    Extra variables are ignored. Literal braces are written ``{{``/``}}``
    (standard ``str.format`` escaping).

    Raises:
        RunnerError: If a placeholder has no matching variable, or the
            template itself is malformed.
    """
    try:
        return template.format(**variables)
    except KeyError as exc:
        missing = exc.args[0] if exc.args else "?"
        raise RunnerError(
            f"Missing variable {missing!r} for placeholder {{{missing}}} "
            f"in prompt (available: {', '.join(sorted(variables)) or 'none'})"
        ) from exc
    except (IndexError, ValueError) as exc:
        raise RunnerError(f"Invalid prompt template: {exc}") from exc


async def run_test_case(
    test_case: TestCaseConfig, provider: Provider, prompt_template: str
) -> TestCaseResult:
    """Run one test case: render, call provider, run all its assertions.

    Assertions run sequentially in suite order (they are cheap/local;
    llm_judge in M4 is the only one doing model I/O). The case passes
    only if every assertion passes.

    Raises:
        RunnerError: Missing variable or unknown assertion type.
        ProviderError: Propagated unchanged from the provider call.
    """
    rendered = render_prompt(prompt_template, test_case.vars)
    response = await provider.complete(rendered)

    assertion_results: list[tuple[AssertionConfig, AssertionResult]] = []
    for config in test_case.assert_:
        try:
            result = await run_assertion(response.text, config)
        except ValueError as exc:
            raise RunnerError(f"Test {test_case.id!r}: {exc}") from exc
        assertion_results.append((config, result))

    return TestCaseResult(
        test_id=test_case.id,
        output=response.text,
        passed=all(result.passed for _, result in assertion_results),
        assertion_results=assertion_results,
        latency_ms=response.latency_ms,
        tokens_in=response.tokens_in,
        tokens_out=response.tokens_out,
    )
