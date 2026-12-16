"""JSON Schema helpers for the v2 server-side game contract."""

from collections.abc import Mapping
from functools import lru_cache
import json
from typing import Any

from jsonschema import Draft202012Validator, ValidationError
from referencing import Registry

SCHEMA_KEYS = frozenset({"state", "move", "view"})


def _check_schema(encoded_schema: str) -> None:
    schema = json.loads(encoded_schema)
    def local_refs(value):
        if isinstance(value, dict):
            for name, child in value.items():
                if name in ("$ref", "$dynamicRef", "$recursiveRef") and (
                    not isinstance(child, str) or not child.startswith("#")
                ):
                    raise ValueError("game schemas may only use local fragment references")
                local_refs(child)
        elif isinstance(value, list):
            for child in value:
                local_refs(child)
    local_refs(schema)
    Draft202012Validator.check_schema(schema)


# A catalog traversal checks over a thousand distinct definitions. Keep room
# for the common ones without reserving as many slots for very large inputs.
# json.dumps emits ASCII, so the small cache holds at most 8 MiB of key text.
_check_small_schema = lru_cache(maxsize=2048)(_check_schema)
_check_large_schema = lru_cache(maxsize=128)(_check_schema)


def _check_schema_once(encoded_schema: str) -> None:
    """Cache only successful checks, keyed by the entire canonical schema."""
    check = _check_small_schema if len(encoded_schema) <= 4096 else _check_large_schema
    check(encoded_schema)


def compile_game_schemas(game_schemas: Mapping[str, Any]) -> dict[str, Draft202012Validator]:
    if set(game_schemas) != SCHEMA_KEYS:
        missing = sorted(SCHEMA_KEYS - set(game_schemas))
        unknown = sorted(set(game_schemas) - SCHEMA_KEYS)
        details = []
        if missing:
            details.append(f"missing {', '.join(missing)}")
        if unknown:
            details.append(f"unknown {', '.join(unknown)}")
        raise ValueError("game_schemas must define state, move, and view (" + "; ".join(details) + ")")

    validators: dict[str, Draft202012Validator] = {}
    for key, schema in game_schemas.items():
        _check_schema_once(json.dumps(schema, sort_keys=True, separators=(",", ":"), allow_nan=False))
        # No implicit URL/file retrieval, even if a future schema keyword
        # introduces another reference form that bypasses the input check.
        validators[key] = Draft202012Validator(schema, registry=Registry())
    return validators


def validation_message(
    validator: Draft202012Validator, value: Any
) -> str | None:
    if validator.schema is True or validator.schema == {}:
        return None
    if validator.is_valid(value):
        return None
    error: ValidationError | None = next(validator.iter_errors(value), None)
    if error is None:
        return None
    path = ".".join(str(part) for part in error.absolute_path) or "$"
    return f"{path}: {error.message}"
