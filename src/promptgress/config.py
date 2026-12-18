"""Pydantic models for REGTEST suite files.

These models describe the *shape* of a suite (see AGENTS.md section 4).
Loading YAML from disk is a separate step; here we only validate data
that has already been parsed into Python objects.
"""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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
