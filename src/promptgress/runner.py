"""Runner: execute a suite (prompt -> provider -> assertions -> results)."""

import asyncio
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from promptgress.assertions.base import AssertionResult
from promptgress.assertions.registry import run_assertion
from promptgress.cache import ResponseCache, cache_key
from promptgress.config import AssertionConfig, SuiteConfig, TestCaseConfig
from promptgress.providers.base import Provider
from promptgress.providers.registry import get_provider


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
    cost: float | None = None
    cached: bool = False


@dataclass(frozen=True)
class SuiteRunResult:
    """All case results of one suite run, in suite-definition order."""

    suite_name: str
    provider: str
    results: list[TestCaseResult]
    prompt_hash: str = ""

    @property
    def total(self) -> int:
        """Number of test cases in the run."""
        return len(self.results)

    @property
    def passed_count(self) -> int:
        """Number of passed test cases."""
        return sum(result.passed for result in self.results)

    @property
    def failed_count(self) -> int:
        """Number of failed test cases."""
        return self.total - self.passed_count

    @property
    def all_passed(self) -> bool:
        """True when every test case passed (what exit code 0 hinges on)."""
        return self.failed_count == 0

    @property
    def total_cost(self) -> float | None:
        """Summed case costs, or None if any case cost is unknown.

        A partial sum would understate the true total, so unknown
        propagates instead of being silently treated as zero.
        """
        if any(case.cost is None for case in self.results):
            return None
        return sum(case.cost for case in self.results if case.cost is not None)


def hash_prompt(prompt_template: str) -> str:
    """Return the SHA-256 hex digest of a prompt template (UTF-8).

    Stored with every run so later steps can tell whether a baseline
    was produced by the same prompt text that just ran.
    """
    return hashlib.sha256(prompt_template.encode("utf-8")).hexdigest()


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
    test_case: TestCaseConfig,
    provider: Provider,
    prompt_template: str,
    *,
    cache: ResponseCache | None = None,
) -> TestCaseResult:
    """Run one test case: render, call provider, run all its assertions.

    Assertions run sequentially in suite order (they are cheap/local;
    llm_judge in M4 is the only one doing model I/O). The case passes
    only if every assertion passes. When ``cache`` is given, an
    identical earlier request (same rendered prompt + provider/model/
    params) is reused without calling the provider again.

    Raises:
        RunnerError: Missing variable or unknown assertion type.
        ProviderError: Propagated unchanged from the provider call.
    """
    rendered = render_prompt(prompt_template, test_case.vars)

    cached = False
    key = cache_key(prompt=rendered, provider=provider) if cache else None
    response = cache.get(key) if cache is not None and key is not None else None
    if response is not None:
        cached = True
    else:
        response = await provider.complete(rendered)
        if cache is not None and key is not None:
            cache.put(key, response)

    assertion_results: list[tuple[AssertionConfig, AssertionResult]] = []
    for config in test_case.assert_:
        try:
            result = await run_assertion(response.text, config, provider=provider)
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
        cost=response.cost,
        cached=cached,
    )


async def run_suite(
    suite: SuiteConfig,
    provider: Provider | None = None,
    *,
    suite_dir: Path,
    max_concurrency: int = 5,
    cache: ResponseCache | None = None,
) -> SuiteRunResult:
    """Run every test case in a suite with bounded concurrency.

    The prompt template is resolved once, before any provider call, so
    a missing prompt file fails fast. Cases run concurrently through an
    ``asyncio.Semaphore`` (at most ``max_concurrency`` provider calls at
    once — important for rate-limited or single-GPU providers), but
    results are returned in suite-definition order, not finish order.

    Args:
        suite: Validated suite configuration.
        provider: Provider to use; built from the suite via the
            registry when omitted.
        suite_dir: Directory containing the suite YAML (for ``prompt_file``).
        max_concurrency: Maximum simultaneous provider calls.
        cache: Optional response cache, shared across cases (identical
            cases in one suite therefore call the provider only once).

    Returns:
        All case results in suite order.

    Raises:
        RunnerError: Invalid ``max_concurrency``, prompt-file problem,
            missing variable, or unknown assertion.
        ProviderError: Unknown suite provider, or a provider call failed.
    """
    if max_concurrency < 1:
        raise RunnerError(f"max_concurrency must be >= 1, got {max_concurrency}")

    prompt_template = resolve_prompt(suite, suite_dir)
    actual_provider = provider if provider is not None else get_provider(suite)
    semaphore = asyncio.Semaphore(max_concurrency)

    async def run_one(test_case: TestCaseConfig) -> TestCaseResult:
        async with semaphore:
            return await run_test_case(
                test_case, actual_provider, prompt_template, cache=cache
            )

    results = await asyncio.gather(*(run_one(test_case) for test_case in suite.tests))
    return SuiteRunResult(
        suite_name=suite.name,
        provider=suite.provider,
        results=list(results),
        prompt_hash=hash_prompt(prompt_template),
    )
