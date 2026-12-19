"""Pydantic models for REGTEST suite files.

These models describe the *shape* of a suite (see AGENTS.md section 4).
``load_suite`` at the bottom of this module handles reading YAML from
disk and turning every failure into one friendly ``SuiteError``.
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)


class AssertionConfig(BaseModel):
    """One assertion on a test case output, e.g. ``contains``.

    YAML uses the keys ``type``, ``value``, ``schema``, ``criteria`` and
    ``threshold``. The Python attribute names ``assert_`` (on the test
    case) and ``schema_`` exist because ``assert`` is a Python keyword
    and to keep the YAML alias explicit; Pydantic maps them via aliases.
    Per-type meaning of ``value`` is checked by the assertion engine
    in M2, not here.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type: str = Field(min_length=1)
    value: Any = None
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    criteria: str | None = None
    threshold: float | None = Field(default=None, ge=0, le=1)


class TestCaseConfig(BaseModel):
    """One test case: variables plus the assertions on its output."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(min_length=1)
    vars: dict[str, Any] = Field(default_factory=dict)
    assert_: list[AssertionConfig] = Field(
        default_factory=list, alias="assert", min_length=1
    )


class SuiteConfig(BaseModel):
    """A whole suite file: prompt, provider/model, and test cases."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str = Field(min_length=1)
    provider: str
    params: dict[str, Any] = Field(default_factory=dict)
    prompt: str | None = None
    prompt_file: Path | None = None
    tests: list[TestCaseConfig] = Field(min_length=1)

    @field_validator("provider")
    @classmethod
    def _provider_must_be_providerSlashModel(cls, value: str) -> str:
        """Require the ``<provider>/<model>`` form, e.g. ``mock/echo``."""
        provider, sep, model = value.partition("/")
        if not sep or not provider.strip() or not model.strip():
            raise ValueError(
                "provider must look like '<provider>/<model>', "
                f"e.g. 'mock/echo'; got {value!r}"
            )
        return value

    @model_validator(mode="after")
    def _exactly_one_prompt_source(self) -> "SuiteConfig":
        """Exactly one of ``prompt`` / ``prompt_file`` must be given."""
        has_prompt = bool(self.prompt and self.prompt.strip())
        has_file = self.prompt_file is not None
        if has_prompt == has_file:
            raise ValueError(
                "give exactly one of 'prompt' or 'prompt_file', not both/neither"
            )
        return self

    @model_validator(mode="after")
    def _test_ids_must_be_unique(self) -> "SuiteConfig":
        """Test case ids are used as keys in results, so they must be unique."""
        ids = [test.id for test in self.tests]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate test ids in suite: {ids}")
        return self

    @property
    def provider_name(self) -> str:
        """The provider part of ``provider``, e.g. ``mock`` in ``mock/echo``."""
        return self.provider.partition("/")[0]

    @property
    def model_name(self) -> str:
        """The model part of ``provider``, e.g. ``echo`` in ``mock/echo``."""
        return self.provider.partition("/")[2]


class SuiteError(Exception):
    """A suite file could not be loaded or is invalid.

    This is the user-facing error type: the CLI (M2) catches it and
    prints the message with exit code 2 instead of a traceback.
    """


def load_suite(path: str | Path) -> SuiteConfig:
    """Load a suite YAML file from disk and validate it.

    Args:
        path: Path to the ``.yaml`` suite file.

    Returns:
        The validated suite configuration.

    Raises:
        SuiteError: If the file is missing, unreadable, not valid YAML,
            empty, not a top-level mapping, or fails validation. The
            message names the offending field where Pydantic reports one.
    """
    suite_path = Path(path)

    try:
        text = suite_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise SuiteError(f"Suite file not found: {suite_path}") from exc
    except OSError as exc:
        raise SuiteError(f"Could not read suite file {suite_path}: {exc}") from exc

    return parse_suite_text(text, suite_path)


def parse_suite_text(text: str, source: str | Path) -> SuiteConfig:
    """Parse and validate suite YAML text already loaded into memory.

    ``source`` is a human-readable origin (a filesystem path, or
    ``"<path> at <ref>"`` for git lookups) used in error messages.
    Raises SuiteError with the same field-level detail as load_suite.
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SuiteError(f"Invalid YAML in {source}: {exc}") from exc

    if data is None:
        raise SuiteError(f"Suite file is empty: {source}")
    if not isinstance(data, dict):
        raise SuiteError(
            f"Suite file {source} must contain a mapping at the top "
            "level (keys like 'name:', 'provider:', 'prompt:', 'tests:')"
        )

    try:
        return SuiteConfig.model_validate(data)
    except ValidationError as exc:
        lines = [
            f"  - {'.'.join(str(part) for part in error['loc']) or 'suite'}: "
            f"{error['msg']}"
            for error in exc.errors()
        ]
        raise SuiteError(f"Invalid suite in {source}:\n" + "\n".join(lines)) from exc
