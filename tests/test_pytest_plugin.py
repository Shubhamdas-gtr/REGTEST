"""Tests for the REGTEST pytest plugin, exercised via nested pytest runs."""

from pathlib import Path

import pytest

# Enables the `pytester` fixture for nested-run plugin tests.
pytest_plugins = ["pytester"]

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


@pytest.fixture(autouse=True)
def _nested_pytest_config(pytester: pytest.Pytester) -> None:
    # Inner projects don't inherit this repo's pyproject pytest config.
    pytester.makeini("[pytest]\nasyncio_default_fixture_loop_scope = function")


@pytest.fixture
def suite_file(pytester: pytest.Pytester) -> Path:
    path = pytester.path / "suite.yaml"
    path.write_text(SUITE, encoding="utf-8")
    return path


def test_regtest_suite_and_provider_fixtures(
    pytester: pytest.Pytester, suite_file: Path
) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.parametrize(
            "regtest_suite", ["suite.yaml"], indirect=True
        )
        def test_suite_loaded(regtest_suite, regtest_provider):
            assert regtest_suite.name == "summarizer"
            assert type(regtest_provider).__name__ == "MockProvider"
            assert regtest_provider.model == "echo"
        """
    )

    result = pytester.runpytest_subprocess()

    result.assert_outcomes(passed=1)


def test_regtest_suite_without_param_is_usage_error(
    pytester: pytest.Pytester, suite_file: Path
) -> None:
    pytester.makepyfile(
        """
        def test_no_param(regtest_suite):
            pass
        """
    )

    result = pytester.runpytest_subprocess()

    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*indirect*"])


def test_regtest_store_fixture_uses_option(
    pytester: pytest.Pytester, suite_file: Path
) -> None:
    db_path = pytester.path / "custom.db"
    pytester.makepyfile(
        """
        def test_store(regtest_store):
            assert regtest_store.db_path.name == "custom.db"
            assert regtest_store.get_latest_run("summarizer") is None
        """
    )

    result = pytester.runpytest_subprocess("--regtest-db-path", str(db_path))

    result.assert_outcomes(passed=1)
    assert db_path.is_file()


def test_regtest_store_fixture_defaults_to_dot_regtest(
    pytester: pytest.Pytester, suite_file: Path
) -> None:
    pytester.makepyfile(
        """
        def test_store(regtest_store):
            assert regtest_store.db_path.name == "regtest.db"
            assert regtest_store.db_path.parent.name == ".regtest"
        """
    )

    result = pytester.runpytest_subprocess()

    result.assert_outcomes(passed=1)


def test_plugin_registers_cli_option(pytester: pytest.Pytester) -> None:
    result = pytester.runpytest_subprocess("--help")

    result.stdout.fnmatch_lines(["*--regtest-db-path*"])
