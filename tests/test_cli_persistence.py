"""CLI persistence tests: runs saved to SQLite, baseline flag works."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from promptgress.cli import app
from promptgress.runner import hash_prompt
from promptgress.store import ResultStore

runner = CliRunner()

PASSING_SUITE = """\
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


def write_suite(tmp_path: Path, content: str = PASSING_SUITE) -> Path:
    suite = tmp_path / "suite.yaml"
    suite.write_text(content, encoding="utf-8")
    return suite


def test_hash_prompt_is_stable_sha256() -> None:
    digest = hash_prompt("Summarize: {text}")

    assert digest == hash_prompt("Summarize: {text}")
    assert digest != hash_prompt("Summarize something else: {text}")
    assert len(digest) == 64
    assert all(char in "0123456789abcdef" for char in digest)


def test_run_saves_run_to_db(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    result = runner.invoke(
        app, ["run", str(write_suite(tmp_path)), "--db-path", str(db_path)]
    )

    assert result.exit_code == 0, result.output
    assert "Saved run" in result.output
    with ResultStore(db_path) as store:
        stored = store.get_latest_run("summarizer")
        baseline = store.get_baseline_run("summarizer")

    assert stored is not None
    assert stored.prompt_hash == hash_prompt("Summarize: {text}")
    assert stored.results[0].passed is True
    assert stored.results[0].output == "Summarize: The cat sat."
    assert baseline is None


def test_save_baseline_flag_marks_run(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    result = runner.invoke(
        app,
        [
            "run",
            str(write_suite(tmp_path)),
            "--db-path",
            str(db_path),
            "--save-baseline",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "baseline" in result.output.lower()
    with ResultStore(db_path) as store:
        baseline = store.get_baseline_run("summarizer")

    assert baseline is not None
    assert baseline.is_baseline is True


def test_second_run_is_latest_but_baseline_stays_first(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    suite = write_suite(tmp_path)
    first = runner.invoke(
        app, ["run", str(suite), "--db-path", str(db_path), "--save-baseline"]
    )
    second = runner.invoke(app, ["run", str(suite), "--db-path", str(db_path)])
    assert first.exit_code == 0 and second.exit_code == 0

    with ResultStore(db_path) as store:
        baseline = store.get_baseline_run("summarizer")
        latest = store.get_latest_run("summarizer")

    assert baseline is not None and latest is not None
    assert latest.id > baseline.id


def test_failing_run_is_still_saved(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    content = PASSING_SUITE.replace('value: "cat"', 'value: "dog"')
    result = runner.invoke(
        app, ["run", str(write_suite(tmp_path, content)), "--db-path", str(db_path)]
    )

    assert result.exit_code == 1, result.output
    with ResultStore(db_path) as store:
        stored = store.get_latest_run("summarizer")
    assert stored is not None
    assert stored.results[0].passed is False


def test_default_db_path_is_dot_regtest_in_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["run", str(write_suite(tmp_path))])

    assert result.exit_code == 0, result.output
    assert (tmp_path / ".regtest" / "regtest.db").is_file()


def test_provider_failure_saves_nothing(tmp_path: Path) -> None:
    db_path = tmp_path / "regtest.db"
    content = PASSING_SUITE.replace("mock/echo", "nope/model")
    result = runner.invoke(
        app, ["run", str(write_suite(tmp_path, content)), "--db-path", str(db_path)]
    )

    assert result.exit_code == 3, result.output
    # The DB file may exist (opened for the cache) but no run was saved.
    if db_path.exists():
        with ResultStore(db_path) as store:
            assert store.get_latest_run("summarizer") is None
