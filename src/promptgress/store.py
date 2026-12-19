"""SQLite result store (stdlib sqlite3, no ORM).

Schema follows AGENTS.md section 5: runs -> results -> assertion_results,
plus the response cache table (populated by the M3 cache step).
The database lives at a caller-chosen path (the CLI uses
``.regtest/regtest.db``); tests use temporary files.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from promptgress.assertions.base import AssertionResult
from promptgress.config import AssertionConfig
from promptgress.runner import SuiteRunResult, TestCaseResult

if TYPE_CHECKING:
    # typing.Self exists only on Python 3.11+; we support 3.10.
    from typing_extensions import Self

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    suite_name TEXT NOT NULL,
    prompt_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    git_ref TEXT,
    is_baseline INTEGER NOT NULL DEFAULT 0 CHECK (is_baseline IN (0, 1)),
    created_at TEXT NOT NULL,
    total_cost REAL,
    total_latency_ms REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    test_id TEXT NOT NULL,
    output TEXT NOT NULL,
    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
    score REAL,
    latency_ms REAL NOT NULL,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cost REAL,
    cached INTEGER NOT NULL DEFAULT 0 CHECK (cached IN (0, 1))
);

CREATE TABLE IF NOT EXISTS assertion_results (
    id INTEGER PRIMARY KEY,
    result_id INTEGER NOT NULL REFERENCES results (id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
    score REAL,
    detail TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runs_suite_baseline
    ON runs (suite_name, is_baseline, id);
CREATE INDEX IF NOT EXISTS idx_results_run ON results (run_id, id);
CREATE INDEX IF NOT EXISTS idx_assertions_result
    ON assertion_results (result_id, id);
"""


@dataclass(frozen=True)
class StoredAssertionResult:
    """One assertion outcome as loaded from the database."""

    type: str
    passed: bool
    score: float | None
    detail: str


@dataclass(frozen=True)
class StoredCaseResult:
    """One test-case outcome as loaded from the database."""

    test_id: str
    output: str
    passed: bool
    score: float | None
    latency_ms: float
    tokens_in: int | None
    tokens_out: int | None
    cached: bool
    assertions: list[StoredAssertionResult] = field(default_factory=list)
    cost: float | None = None


@dataclass(frozen=True)
class StoredRun:
    """One full suite run as loaded from the database (baseline-ready)."""

    id: int
    suite_name: str
    prompt_hash: str
    provider: str
    model: str
    git_ref: str | None
    is_baseline: bool
    created_at: str
    total_cost: float | None
    total_latency_ms: float
    results: list[StoredCaseResult] = field(default_factory=list)


def stored_run_to_suite_run(stored: StoredRun) -> SuiteRunResult:
    """Convert a loaded stored run back into the runner's result types.

    Assertion configs are reconstructed with their type only (the DB
    schema intentionally does not store expected values/schemas) —
    enough for reporting and comparison display.
    """
    return SuiteRunResult(
        suite_name=stored.suite_name,
        provider=f"{stored.provider}/{stored.model}",
        prompt_hash=stored.prompt_hash,
        results=[
            TestCaseResult(
                test_id=case.test_id,
                output=case.output,
                passed=case.passed,
                assertion_results=[
                    (
                        AssertionConfig(type=assertion.type),
                        AssertionResult(
                            passed=assertion.passed,
                            score=assertion.score,
                            detail=assertion.detail,
                        ),
                    )
                    for assertion in case.assertions
                ],
                latency_ms=case.latency_ms,
                tokens_in=case.tokens_in,
                tokens_out=case.tokens_out,
                cost=case.cost,
                cached=case.cached,
            )
            for case in stored.results
        ],
    )


def suite_run_to_stored_run(
    run: SuiteRunResult,
    *,
    run_id: int = 0,
    is_baseline: bool = False,
    git_ref: str | None = None,
    created_at: str = "",
) -> StoredRun:
    """Convert an in-memory run into the stored-run shape (no I/O).

    Used for ``compare --against``, where the baseline side is executed
    fresh from a git ref and never saved: ``run_id`` stays 0 ("not a
    database row") and ``git_ref`` records where it came from.
    """
    provider_name, sep, model = run.provider.partition("/")
    if not sep or not provider_name or not model:
        raise ValueError(
            f"run.provider must look like '<provider>/<model>', got {run.provider!r}"
        )
    return StoredRun(
        id=run_id,
        suite_name=run.suite_name,
        prompt_hash=run.prompt_hash,
        provider=provider_name,
        model=model,
        git_ref=git_ref,
        is_baseline=is_baseline,
        created_at=created_at,
        total_cost=run.total_cost,
        total_latency_ms=sum(case.latency_ms for case in run.results),
        results=[
            StoredCaseResult(
                test_id=case.test_id,
                output=case.output,
                passed=case.passed,
                score=None,
                latency_ms=case.latency_ms,
                tokens_in=case.tokens_in,
                tokens_out=case.tokens_out,
                cached=case.cached,
                assertions=[
                    StoredAssertionResult(
                        type=config.type,
                        passed=result.passed,
                        score=result.score,
                        detail=result.detail,
                    )
                    for config, result in case.assertion_results
                ],
                cost=case.cost,
            )
            for case in run.results
        ],
    )


class ResultStore:
    """Save and load suite runs in a local SQLite database file."""

    def __init__(self, db_path: str | Path) -> None:
        """Open (creating if needed) the database at ``db_path``."""
        self.db_path: Path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.executescript(_SCHEMA)
            self._add_cost_column_if_missing()
            self._conn.commit()
        except sqlite3.Error:
            # Init failed (e.g. garbage DB file): don't leak the connection.
            self._conn.close()
            raise

    def _add_cost_column_if_missing(self) -> None:
        """Migrate pre-cost databases: add results.cost when absent."""
        columns = {
            str(row["name"]) for row in self._conn.execute("PRAGMA table_info(results)")
        }
        if columns and "cost" not in columns:
            self._conn.execute("ALTER TABLE results ADD COLUMN cost REAL")

    def close(self) -> None:
        """Close the underlying database connection."""
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def save_run(
        self,
        run: SuiteRunResult,
        *,
        prompt_hash: str | None = None,
        is_baseline: bool = False,
        git_ref: str | None = None,
        total_cost: float | None = None,
    ) -> int:
        """Persist one suite run atomically; return its new run id.

        The run row, all case results, and all assertion results are
        written in a single transaction: either everything is stored
        or (on error) nothing is.

        Args:
            run: The finished in-memory run to persist.
            prompt_hash: Hash of the prompt template that produced it.
                Defaults to ``run.prompt_hash`` (set by the runner).
            is_baseline: Mark this run as the suite's baseline.
            git_ref: Git ref the run belongs to, when known (M6).
            total_cost: Total provider cost override. When omitted, the
                run's summed case costs are used (None if any is unknown).
        """
        provider_name, sep, model = run.provider.partition("/")
        if not sep or not provider_name or not model:
            raise ValueError(
                "run.provider must look like '<provider>/<model>', "
                f"got {run.provider!r}"
            )
        effective_prompt_hash = (
            prompt_hash if prompt_hash is not None else run.prompt_hash
        )
        if not effective_prompt_hash:
            raise ValueError(
                "prompt_hash is required (pass it explicitly or use a "
                "run produced by run_suite, which sets prompt_hash)"
            )

        created_at = datetime.now(timezone.utc).isoformat()
        total_latency_ms = sum(case.latency_ms for case in run.results)
        effective_total_cost = total_cost if total_cost is not None else run.total_cost

        with self._conn:  # commits on success, rolls back on exception
            cursor = self._conn.execute(
                """
                INSERT INTO runs (
                    suite_name, prompt_hash, provider, model, git_ref,
                    is_baseline, created_at, total_cost, total_latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.suite_name,
                    effective_prompt_hash,
                    provider_name,
                    model,
                    git_ref,
                    int(is_baseline),
                    created_at,
                    effective_total_cost,
                    total_latency_ms,
                ),
            )
            run_id = int(cursor.lastrowid)

            for case in run.results:
                cursor = self._conn.execute(
                    """
                    INSERT INTO results (
                        run_id, test_id, output, passed, score, latency_ms,
                        tokens_in, tokens_out, cost, cached
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        case.test_id,
                        case.output,
                        int(case.passed),
                        None,  # per-case aggregate score: not used yet
                        case.latency_ms,
                        case.tokens_in,
                        case.tokens_out,
                        case.cost,
                        int(case.cached),
                    ),
                )
                result_id = int(cursor.lastrowid)

                for config, assertion_result in case.assertion_results:
                    self._conn.execute(
                        """
                        INSERT INTO assertion_results (
                            result_id, type, passed, score, detail
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            result_id,
                            config.type,
                            int(assertion_result.passed),
                            assertion_result.score,
                            assertion_result.detail,
                        ),
                    )
        return run_id

    def get_cached_response(self, key: str) -> str | None:
        """Return the cached response text for ``key``, or None on a miss."""
        row = self._conn.execute(
            "SELECT response FROM cache WHERE key = ?", (key,)
        ).fetchone()
        return str(row["response"]) if row is not None else None

    def put_cached_response(self, key: str, response: str) -> None:
        """Store (or replace) the cached response text for ``key``."""
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO cache (key, response, created_at)
                VALUES (?, ?, ?)
                """,
                (key, response, created_at),
            )

    def get_run(self, run_id: int) -> StoredRun | None:
        """Load one run by id, or return None if it does not exist."""
        row = self._conn.execute(
            "SELECT * FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
        return self._load_run(row) if row is not None else None

    def get_latest_run(self, suite_name: str) -> StoredRun | None:
        """Load the most recently saved run for a suite, if any."""
        row = self._conn.execute(
            "SELECT * FROM runs WHERE suite_name = ? ORDER BY id DESC LIMIT 1",
            (suite_name,),
        ).fetchone()
        return self._load_run(row) if row is not None else None

    def get_latest_run_overall(self) -> StoredRun | None:
        """Load the most recently saved run of any suite, if any."""
        row = self._conn.execute(
            "SELECT * FROM runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return self._load_run(row) if row is not None else None

    def get_baseline_run(self, suite_name: str) -> StoredRun | None:
        """Load the most recent baseline run for a suite, if any."""
        row = self._conn.execute(
            """
            SELECT * FROM runs
            WHERE suite_name = ? AND is_baseline = 1
            ORDER BY id DESC LIMIT 1
            """,
            (suite_name,),
        ).fetchone()
        return self._load_run(row) if row is not None else None

    def _load_run(self, row: sqlite3.Row) -> StoredRun:
        cases = [
            self._load_case(case_row)
            for case_row in self._conn.execute(
                "SELECT * FROM results WHERE run_id = ? ORDER BY id",
                (row["id"],),
            ).fetchall()
        ]
        return StoredRun(
            id=int(row["id"]),
            suite_name=str(row["suite_name"]),
            prompt_hash=str(row["prompt_hash"]),
            provider=str(row["provider"]),
            model=str(row["model"]),
            git_ref=row["git_ref"],
            is_baseline=bool(row["is_baseline"]),
            created_at=str(row["created_at"]),
            total_cost=(
                float(row["total_cost"]) if row["total_cost"] is not None else None
            ),
            total_latency_ms=float(row["total_latency_ms"]),
            results=cases,
        )

    def _load_case(self, row: sqlite3.Row) -> StoredCaseResult:
        assertions = [
            StoredAssertionResult(
                type=str(assertion["type"]),
                passed=bool(assertion["passed"]),
                score=(
                    float(assertion["score"])
                    if assertion["score"] is not None
                    else None
                ),
                detail=str(assertion["detail"]),
            )
            for assertion in self._conn.execute(
                "SELECT * FROM assertion_results WHERE result_id = ? ORDER BY id",
                (row["id"],),
            ).fetchall()
        ]
        return StoredCaseResult(
            test_id=str(row["test_id"]),
            output=str(row["output"]),
            passed=bool(row["passed"]),
            score=float(row["score"]) if row["score"] is not None else None,
            latency_ms=float(row["latency_ms"]),
            tokens_in=row["tokens_in"],
            tokens_out=row["tokens_out"],
            cached=bool(row["cached"]),
            assertions=assertions,
            cost=float(row["cost"]) if row["cost"] is not None else None,
        )
