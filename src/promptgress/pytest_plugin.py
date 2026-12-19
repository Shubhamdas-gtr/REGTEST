"""REGTEST pytest plugin: suite/provider/store fixtures for user tests.

Loaded automatically via the ``pytest11`` entry point when
``promptgress`` is installed. Fixtures are deliberately small building
blocks over the same loader/registry/store the CLI uses:

- ``regtest_suite`` — indirect-parametrized suite path → ``SuiteConfig``
- ``regtest_provider`` — the suite's provider instance (via registry)
- ``regtest_store`` — a ``ResultStore`` (closed at teardown), path from
  ``--regtest-db-path`` or the default ``.regtest/regtest.db``

Example::

    @pytest.mark.parametrize("regtest_suite", ["suite.yaml"], indirect=True)
    def test_prompt(regtest_suite, regtest_provider):
        ...
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    # Deferred: importing REGTEST submodules at plugin load would slow
    # every pytest startup (and pre-import the package before coverage).
    from promptgress.config import SuiteConfig
    from promptgress.providers.base import Provider

_DEFAULT_DB_PATH = Path(".regtest/regtest.db")


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register the --regtest-db-path option."""
    group = parser.getgroup(
        "regtest", "REGTEST prompt regression testing", after="terminal"
    )
    group.addoption(
        "--regtest-db-path",
        action="store",
        default=None,
        metavar="PATH",
        help="Where REGTEST stores runs (default: .regtest/regtest.db).",
    )


@pytest.fixture
def regtest_suite(request: pytest.FixtureRequest) -> SuiteConfig:
    """Load a suite YAML file given via indirect parametrization.

    Usage:
        @pytest.mark.parametrize("regtest_suite", ["suite.yaml"], indirect=True)
        def test_x(regtest_suite): ...
    """
    path = getattr(request, "param", None)
    if path is None:
        raise pytest.UsageError(
            "regtest_suite requires indirect parametrization with a suite "
            "path, e.g. @pytest.mark.parametrize('regtest_suite', "
            "['suite.yaml'], indirect=True)"
        )
    from promptgress.config import load_suite

    return load_suite(path)


@pytest.fixture
def regtest_provider(regtest_suite: SuiteConfig) -> Provider:
    """Return the provider instance for the parametrized suite."""
    from promptgress.providers.registry import get_provider

    return get_provider(regtest_suite)


@pytest.fixture
def regtest_store(request: pytest.FixtureRequest) -> Any:
    """Yield a ResultStore (closed at teardown).

    Path comes from --regtest-db-path when given, else the default
    .regtest/regtest.db relative to the current working directory.
    """
    from promptgress.store import ResultStore

    option = request.config.getoption("--regtest-db-path")
    db_path = Path(option) if option else _DEFAULT_DB_PATH
    store = ResultStore(db_path)
    yield store
    store.close()
