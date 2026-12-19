"""json_valid / json_schema assertions: structure checks on JSON output."""

import json
from typing import Any

from jsonschema import SchemaError
from jsonschema.validators import validator_for

from promptgress.assertions.base import Assertion, AssertionResult
from promptgress.config import AssertionConfig
from promptgress.providers.base import Provider


def _parse_output(output: str) -> tuple[Any, AssertionResult | None]:
    """Parse output as JSON; return (value, None) or (None, failure)."""
    try:
        return json.loads(output), None
    except (json.JSONDecodeError, ValueError) as exc:
        return None, AssertionResult(
            passed=False, detail=f"output is not valid JSON: {exc}"
        )


class JsonValidAssertion(Assertion):
    """Pass if the output parses as JSON (any JSON value, not only objects)."""

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        _, failure = _parse_output(output)
        if failure is not None:
            return failure
        return AssertionResult(passed=True, detail="output is valid JSON")


class JsonSchemaAssertion(Assertion):
    """Pass if the output is JSON matching ``config.schema_``.

    Uses the ``jsonschema`` library (JSON Schema Draft 2020-12 validator,
    selected automatically from the schema's ``$schema`` key if present).
    """

    async def check(
        self,
        output: str,
        config: AssertionConfig,
        provider: Provider | None = None,
    ) -> AssertionResult:
        schema = config.schema_
        if not isinstance(schema, dict) or not schema:
            return AssertionResult(
                passed=False,
                detail="json_schema assertion requires a 'schema' object",
            )

        validator_cls = validator_for(schema)
        try:
            validator_cls.check_schema(schema)
        except SchemaError as exc:
            return AssertionResult(
                passed=False, detail=f"invalid JSON Schema: {exc.message}"
            )

        data, failure = _parse_output(output)
        if failure is not None:
            return failure

        validator = validator_cls(schema)
        errors = list(validator.iter_errors(data))
        if not errors:
            return AssertionResult(passed=True, detail="output matches the JSON schema")
        first = errors[0]
        location = ".".join(str(part) for part in first.absolute_path) or "$"
        return AssertionResult(
            passed=False,
            detail=f"output does not match schema at {location}: {first.message}",
        )
