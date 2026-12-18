"""Tests for the YAML suite loader (offline; files live in tmp_path)."""

from pathlib import Path

import pytest

from promptgress.config import SuiteError, load_suite

VALID_YAML = """\
name: summarizer
provider: mock/echo
prompt: "Summarize: {text}"
tests:
  - id: short-sentence
    vars:
      text: "The cat sat on the mat."
    assert:
      - type: contains
        value: "cat"
"""


def test_load_suite_from_yaml_file(tmp_path: Path) -> None:
    suite_file = tmp_path / "suite.yaml"
    suite_file.write_text(VALID_YAML, encoding="utf-8")

    suite = load_suite(suite_file)

    assert suite.name == "summarizer"
    assert suite.provider_name == "mock"
    assert suite.tests[0].vars == {"text": "The cat sat on the mat."}


def test_missing_file_raises_suite_error(tmp_path: Path) -> None:
    with pytest.raises(SuiteError, match="not found"):
        load_suite(tmp_path / "missing.yaml")


def test_invalid_yaml_raises_suite_error(tmp_path: Path) -> None:
    suite_file = tmp_path / "suite.yaml"
    suite_file.write_text("name: [unclosed\n", encoding="utf-8")

    with pytest.raises(SuiteError, match="Invalid YAML"):
        load_suite(suite_file)


def test_empty_file_raises_suite_error(tmp_path: Path) -> None:
    suite_file = tmp_path / "suite.yaml"
    suite_file.write_text("", encoding="utf-8")

    with pytest.raises(SuiteError, match="empty"):
        load_suite(suite_file)


def test_top_level_list_raises_suite_error(tmp_path: Path) -> None:
    suite_file = tmp_path / "suite.yaml"
    suite_file.write_text("- just\n- a\n- list\n", encoding="utf-8")

    with pytest.raises(SuiteError, match="mapping"):
        load_suite(suite_file)


def test_validation_error_names_the_field(tmp_path: Path) -> None:
    suite_file = tmp_path / "suite.yaml"
    # No prompt and no prompt_file -> the model validator must explain itself.
    suite_file.write_text(
        "name: summarizer\n"
        "provider: mock/echo\n"
        "tests:\n"
        "  - id: t1\n"
        "    assert:\n"
        "      - type: contains\n"
        "        value: cat\n",
        encoding="utf-8",
    )

    with pytest.raises(SuiteError) as excinfo:
        load_suite(suite_file)

    message = str(excinfo.value)
    assert "Invalid suite" in message
    assert "prompt" in message


def test_validation_error_points_into_tests(tmp_path: Path) -> None:
    suite_file = tmp_path / "suite.yaml"
    suite_file.write_text(
        "name: summarizer\n"
        "provider: mock/echo\n"
        "prompt: 'Hi {text}'\n"
        "tests:\n"
        "  - id: t1\n"
        "    assert:\n"
        "      - type: llm_judge\n"
        "        criteria: 'ok'\n"
        "        threshold: 1.5\n",
        encoding="utf-8",
    )

    with pytest.raises(SuiteError) as excinfo:
        load_suite(suite_file)

    message = str(excinfo.value)
    assert "tests.0" in message
    assert "threshold" in message
