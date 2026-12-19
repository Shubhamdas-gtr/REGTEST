"""Response-cache tests: key canonicalisation, hit/miss, CLI behaviour."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from promptgress.cache import ResponseCache, cache_key
from promptgress.cli import app
from promptgress.config import SuiteConfig
from promptgress.providers.base import Provider, ProviderError, ProviderResponse
from promptgress.providers.mock import MockProvider
from promptgress.runner import run_test_case
from promptgress.store import ResultStore

runner = CliRunner()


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


class CountingProvider(Provider):
    """Echoes like the mock but counts how often it was really called."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.calls = 0

    async def complete(self, prompt: str) -> ProviderResponse:
        self.calls += 1
        return ProviderResponse(text=prompt, latency_ms=0.0)


class BrokenProvider(Provider):
    async def complete(self, prompt: str) -> ProviderResponse:
        raise ProviderError("provider is down")


def test_cache_key_ignores_param_order_but_not_values() -> None:
    first = MockProvider(model="echo", params={"b": 2, "a": 1})
    second = MockProvider(model="echo", params={"a": 1, "b": 2})
    different = MockProvider(model="echo", params={"a": 1, "b": 3})

    assert cache_key(prompt="hi", provider=first) == cache_key(
        prompt="hi", provider=second
    )
    assert cache_key(prompt="hi", provider=first) != cache_key(
        prompt="hi", provider=different
    )
    assert cache_key(prompt="hi", provider=first) != cache_key(
        prompt="bye", provider=first
    )
    assert cache_key(prompt="hi", provider=first) != cache_key(
        prompt="hi", provider=MockProvider(model="other", params={"a": 1, "b": 2})
    )


def test_store_cache_roundtrip_and_replace(tmp_path: Path) -> None:
    with ResultStore(tmp_path / "db.sqlite") as store:
        assert store.get_cached_response("k") is None
        store.put_cached_response("k", "first")
        store.put_cached_response("k", "second")
        assert store.get_cached_response("k") == "second"


@pytest.mark.asyncio
async def test_runner_uses_cache_on_second_call(tmp_path: Path) -> None:
    suite = make_suite()
    provider = CountingProvider(model="echo")
    with ResultStore(tmp_path / "db.sqlite") as store:
        cache = ResponseCache(store)
        first = await run_test_case(
            suite.tests[0], provider, suite.prompt or "", cache=cache
        )
        second = await run_test_case(
            suite.tests[0], provider, suite.prompt or "", cache=cache
        )

        assert first.cached is False
        assert second.cached is True
        assert second.output == first.output == "Summarize: The cat sat."
        assert provider.calls == 1


@pytest.mark.asyncio
async def test_runner_serves_seeded_cache_without_calling_provider(
    tmp_path: Path,
) -> None:
    suite = make_suite()
    provider = BrokenProvider(model="broken")
    with ResultStore(tmp_path / "db.sqlite") as store:
        cache = ResponseCache(store)
        key = cache_key(prompt="Summarize: The cat sat.", provider=provider)
        cache.put(key, ProviderResponse(text="Summarize: The cat sat.", latency_ms=99))

        result = await run_test_case(
            suite.tests[0], provider, suite.prompt or "", cache=cache
        )

    assert result.cached is True
    assert result.passed is True
    assert result.latency_ms == 0.0
    assert result.cost == 0.0


@pytest.mark.asyncio
async def test_different_vars_miss_cache(tmp_path: Path) -> None:
    provider = CountingProvider(model="echo")
    with ResultStore(tmp_path / "db.sqlite") as store:
        cache = ResponseCache(store)
        first_suite = make_suite()
        await run_test_case(
            first_suite.tests[0], provider, first_suite.prompt or "", cache=cache
        )
        second_suite = make_suite(
            tests=[
                {
                    "id": "t2",
                    "vars": {"text": "The dog sat."},
                    "assert": [{"type": "contains", "value": "dog"}],
                }
            ]
        )
        second = await run_test_case(
            second_suite.tests[0], provider, second_suite.prompt or "", cache=cache
        )

    assert second.cached is False
    assert provider.calls == 2


SUITE = """\
name: summarizer
provider: mock/echo
prompt: "Summarize: {text}"
tests:
  - id: has-cat
    vars:
      text: "The cat sat."
    assert:
      - type: contains
        value: "cat"
"""


def test_cli_second_run_uses_cache(tmp_path: Path) -> None:
    suite = tmp_path / "suite.yaml"
    suite.write_text(SUITE, encoding="utf-8")
    db_path = tmp_path / "regtest.db"

    first = runner.invoke(app, ["run", str(suite), "--db-path", str(db_path)])
    second = runner.invoke(app, ["run", str(suite), "--db-path", str(db_path)])

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    with ResultStore(db_path) as store:
        latest = store.get_latest_run("summarizer")
    assert latest is not None
    assert latest.results[0].cached is True


def test_cli_compare_bypasses_cache(tmp_path: Path) -> None:
    suite = tmp_path / "suite.yaml"
    db_path = tmp_path / "regtest.db"
    suite.write_text(SUITE, encoding="utf-8")
    seeded = runner.invoke(
        app,
        ["run", str(suite), "--db-path", str(db_path), "--save-baseline"],
    )
    assert seeded.exit_code == 0, seeded.output

    # Poison the cache for the *new* prompt: if compare used the cache,
    # it would see this wrong output and report a regression.
    new_prompt = "Please summarize: The cat sat."
    with ResultStore(db_path) as store:
        cache = ResponseCache(store)
        poison_key = cache_key(prompt=new_prompt, provider=MockProvider(model="echo"))
        cache.put(poison_key, ProviderResponse(text="totally wrong", latency_ms=0.0))

    suite.write_text(
        SUITE.replace("Summarize: {text}", "Please summarize: {text}"),
        encoding="utf-8",
    )
    result = runner.invoke(app, ["compare", str(suite), "--db-path", str(db_path)])

    assert result.exit_code == 0, result.output
    assert "prompt has changed" in result.output
    assert "0 regressed" in result.output
