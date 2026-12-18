"""The bundled example suite must always load and stay valid."""

from pathlib import Path

from promptgress.config import load_suite
from promptgress.providers.mock import MockProvider
from promptgress.providers.registry import get_provider

EXAMPLE_SUITE = Path(__file__).parent.parent / "examples" / "summarizer.yaml"


def test_example_suite_loads() -> None:
    suite = load_suite(EXAMPLE_SUITE)

    assert suite.name == "summarizer"
    assert suite.provider_name == "mock"
    assert suite.model_name == "echo"
    assert [test.id for test in suite.tests] == [
        "short-sentence",
        "mentions-input",
    ]


def test_example_suite_resolves_to_mock_provider() -> None:
    provider = get_provider(load_suite(EXAMPLE_SUITE))

    assert isinstance(provider, MockProvider)
    assert provider.model == "echo"
