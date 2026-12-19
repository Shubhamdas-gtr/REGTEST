"""Tests for the SQLite result store (temp DB files, offline)."""

import sqlite3
from pathlib import Path

import pytest

from promptgress.assertions.base import AssertionResult
from promptgress.config import AssertionConfig
from promptgress.runner import SuiteRunResult
from promptgress.runner import TestCaseResult as CaseResult
from promptgress.store import ResultStore


def make_run(suite_name: str = "summarizer") -> SuiteRunResult:
    return SuiteRunResult(
        suite_name=suite_name,
        provider="mock/echo",
        results=[
            CaseResult(
                test_id="has-cat",
                output="The cat sat.",
                passed=True,
                assertion_results=[
                    (
                        AssertionConfig(type="contains", value="cat"),
                        AssertionResult(passed=True, detail="output contains 'cat'"),
                    )
                ],
                latency_ms=1.5,
                tokens_in=10,
                tokens_out=3,
                cost=0.5,
                cached=False,
            ),
            CaseResult(
                test_id="has-dog",
                output="The cat sat.",
                passed=False,
                assertion_results=[
                    (
                        AssertionConfig(type="contains", value="dog"),
                        AssertionResult(
                            passed=False,
                            score=0.25,
                            detail="output does not contain 'dog'",
                        ),
                    )
                ],
                latency_ms=2.5,
                tokens_in=10,
                tokens_out=4,
                cost=0.25,
                cached=True,
            ),
        ],
    )


def test_save_and_get_run_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    with ResultStore(db_path) as store:
        run_id = store.save_run(
            make_run(),
            prompt_hash="abc123",
            is_baseline=True,
            git_ref="main",
            total_cost=0.0,
        )
        stored = store.get_run(run_id)

    assert stored is not None
    assert stored.id == run_id
    assert stored.suite_name == "summarizer"
    assert stored.prompt_hash == "abc123"
    assert stored.provider == "mock"
    assert stored.model == "echo"
    assert stored.git_ref == "main"
    assert stored.is_baseline is True
    assert stored.total_cost == 0.0
    assert stored.total_latency_ms == pytest.approx(4.0)
    assert stored.created_at  # ISO timestamp set by the store

    assert [case.test_id for case in stored.results] == ["has-cat", "has-dog"]
    first, second = stored.results
    assert first.passed is True
    assert first.tokens_in == 10
    assert first.cost == 0.5
    assert first.cached is False
    assert first.assertions[0].type == "contains"
    assert first.assertions[0].passed is True
    assert first.assertions[0].detail == "output contains 'cat'"

    assert second.passed is False
    assert second.cached is True
    assert second.cost == 0.25
    assert second.assertions[0].score == 0.25


def test_latest_and_baseline_queries(tmp_path: Path) -> None:
    with ResultStore(tmp_path / "regtest.db") as store:
        baseline_id = store.save_run(make_run(), prompt_hash="h1", is_baseline=True)
        latest_id = store.save_run(make_run(), prompt_hash="h2")
        other_id = store.save_run(
            make_run(suite_name="other"), prompt_hash="h3", is_baseline=True
        )

        assert store.get_run(baseline_id) is not None
        latest = store.get_latest_run("summarizer")
        baseline = store.get_baseline_run("summarizer")
        other_latest = store.get_latest_run("other")

    assert latest is not None and latest.id == latest_id
    assert baseline is not None and baseline.id == baseline_id
    assert other_latest is not None and other_latest.id == other_id


def test_missing_runs_return_none(tmp_path: Path) -> None:
    with ResultStore(tmp_path / "regtest.db") as store:
        assert store.get_run(999) is None
        assert store.get_latest_run("nope") is None
        assert store.get_baseline_run("nope") is None


def test_data_survives_reopening_the_database(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "regtest.db"  # parent must be created
    with ResultStore(db_path) as store:
        run_id = store.save_run(make_run(), prompt_hash="abc123")

    with ResultStore(db_path) as reopened:
        stored = reopened.get_run(run_id)

    assert stored is not None
    assert stored.results[0].output == "The cat sat."


def test_pre_cost_database_is_migrated(tmp_path: Path) -> None:
    db_path = tmp_path / "old.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE runs (
            id INTEGER PRIMARY KEY, suite_name TEXT NOT NULL,
            prompt_hash TEXT NOT NULL, provider TEXT NOT NULL,
            model TEXT NOT NULL, git_ref TEXT,
            is_baseline INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, total_cost REAL,
            total_latency_ms REAL NOT NULL
        );
        CREATE TABLE results (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES runs (id),
            test_id TEXT NOT NULL, output TEXT NOT NULL,
            passed INTEGER NOT NULL, score REAL,
            latency_ms REAL NOT NULL, tokens_in INTEGER,
            tokens_out INTEGER,
            cached INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE assertion_results (
            id INTEGER PRIMARY KEY,
            result_id INTEGER NOT NULL REFERENCES results (id),
            type TEXT NOT NULL, passed INTEGER NOT NULL,
            score REAL, detail TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE cache (
            key TEXT PRIMARY KEY, response TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    conn.close()

    with ResultStore(db_path) as store:
        run_id = store.save_run(make_run(), prompt_hash="abc123")
        stored = store.get_run(run_id)

    assert stored is not None
    assert stored.results[0].cost == 0.5
    assert stored.total_cost == 0.75
