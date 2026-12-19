"""Targeted tests for error branches not covered by the main suites."""

import sys
import types
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

import promptgress.assertions.similarity as similarity_module
from promptgress.assertions.judge import LlmJudgeAssertion
from promptgress.assertions.registry import run_assertion
from promptgress.assertions.similarity import SimilarityAssertion
from promptgress.cli import app
from promptgress.config import AssertionConfig, SuiteError, load_suite
from promptgress.providers.base import Provider, ProviderError, ProviderResponse
from promptgress.providers.ollama import OllamaProvider
from promptgress.store import ResultStore

runner = CliRunner()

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


def write_suite(tmp_path: Path) -> Path:
    suite = tmp_path / "suite.yaml"
    suite.write_text(SUITE, encoding="utf-8")
    return suite


def test_load_suite_directory_is_friendly_error(tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match="Could not read"):
        load_suite(tmp_path)


def test_store_rejects_bad_provider_and_missing_prompt_hash(
    tmp_path: Path,
) -> None:
    from promptgress.runner import SuiteRunResult

    with ResultStore(tmp_path / "db.sqlite") as store:
        bad_provider = SuiteRunResult(
            suite_name="s", provider="echo", results=[], prompt_hash="h"
        )
        with pytest.raises(ValueError, match="provider.*<provider>/<model>"):
            store.save_run(bad_provider)

        no_hash = SuiteRunResult(suite_name="s", provider="mock/echo", results=[])
        with pytest.raises(ValueError, match="prompt_hash is required"):
            store.save_run(no_hash)


@pytest.mark.asyncio
async def test_similarity_wrong_vector_count_and_non_numeric() -> None:
    one_vector = SimilarityAssertion(embedder=lambda texts: [[1.0, 0.0]])
    result = await one_vector.check(
        "out", AssertionConfig(type="similarity", value="expected")
    )
    assert result.passed is False
    assert "unexpected number of vectors" in result.detail

    non_numeric = SimilarityAssertion(
        embedder=lambda texts: [["a", 0.0], [1.0, 0.0]]  # type: ignore[arg-type]
    )
    result = await non_numeric.check(
        "out", AssertionConfig(type="similarity", value="expected")
    )
    assert result.passed is False
    assert "unusable vectors" in result.detail


@pytest.mark.asyncio
async def test_similarity_default_embedder_with_fake_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[str] = []

    class FakeVector:
        def __init__(self, text: str) -> None:
            self.text = text

        def tolist(self) -> list[float]:
            return [1.0, 0.0] if "hello" in self.text else [0.0, 1.0]

    class FakeModel:
        def encode(self, texts: list[str]) -> list[FakeVector]:
            return [FakeVector(text) for text in texts]

    def fake_sentence_transformer(name: str) -> FakeModel:
        created.append(name)
        return FakeModel()

    fake_module = types.ModuleType("sentence_transformers")
    fake_module.SentenceTransformer = fake_sentence_transformer  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_module)
    monkeypatch.setattr(similarity_module, "_MODEL", None)

    assertion = SimilarityAssertion()
    result = await assertion.check(
        "hello world", AssertionConfig(type="similarity", value="hello")
    )

    assert result.passed is True
    assert created == ["all-MiniLM-L6-v2"]


@pytest.mark.asyncio
async def test_judge_malformed_brace_response_is_unparseable() -> None:
    class Judge(Provider):
        async def complete(self, prompt: str) -> ProviderResponse:
            return ProviderResponse(text="{not json", latency_ms=0.0)

    result = await LlmJudgeAssertion().check(
        "x",
        AssertionConfig(type="llm_judge", criteria="ok"),
        provider=Judge(model="j"),
    )

    assert result.passed is False
    assert "unparseable" in result.detail


@pytest.mark.asyncio
async def test_not_contains_invalid_value_is_failed_result() -> None:
    result = await run_assertion(
        "hello", AssertionConfig(type="not_contains", value=123)
    )

    assert result.passed is False
    assert "non-empty string" in result.detail


def _ollama(handler: Callable[[httpx.Request], httpx.Response]) -> OllamaProvider:
    return OllamaProvider(model="llama3.2:3b", transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_ollama_invalid_json_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    with pytest.raises(ProviderError, match="invalid JSON"):
        await _ollama(handler).complete("hi")


@pytest.mark.asyncio
async def test_cloud_non_json_error_body_uses_text_detail() -> None:
    from promptgress.providers.anthropic import AnthropicProvider
    from promptgress.providers.openai import OpenAIProvider

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    with pytest.raises(ProviderError, match="boom"):
        await OpenAIProvider(
            model="gpt-4o-mini",
            api_key="k",
            transport=httpx.MockTransport(handler),
        ).complete("hi")

    with pytest.raises(ProviderError, match="boom"):
        await AnthropicProvider(
            model="claude-sonnet-4-6",
            api_key="k",
            transport=httpx.MockTransport(handler),
        ).complete("hi")


def test_cli_save_failure_exits_three(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "run",
            str(write_suite(tmp_path)),
            "--db-path",
            str(blocker / "regtest.db"),
        ],
    )

    assert result.exit_code == 3, result.output
    assert "Failed to save run" in result.output


def test_cli_compare_and_report_read_failures_exit_three(tmp_path: Path) -> None:
    garbage_db = tmp_path / "garbage.db"
    garbage_db.write_bytes(b"this is not a sqlite database")

    compare_result = runner.invoke(
        app,
        [
            "compare",
            str(write_suite(tmp_path)),
            "--db-path",
            str(garbage_db),
        ],
    )
    assert compare_result.exit_code == 3, compare_result.output
    assert "Failed to read baseline" in compare_result.output

    report_result = runner.invoke(app, ["report", "--db-path", str(garbage_db)])
    assert report_result.exit_code == 3, report_result.output
    assert "Failed to read runs" in report_result.output


def test_cli_report_write_failure_exits_three(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    seeded = runner.invoke(
        app, ["run", str(write_suite(tmp_path)), "--db-path", str(db_path)]
    )
    assert seeded.exit_code == 0, seeded.output

    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    result = runner.invoke(
        app,
        [
            "report",
            "--db-path",
            str(db_path),
            "--output",
            str(blocker / "out.md"),
        ],
    )

    assert result.exit_code == 3, result.output
    assert "Failed to write report" in result.output
