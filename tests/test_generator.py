from __future__ import annotations

from effectlint.generator import example_from_schema


def test_generates_required_object_fields() -> None:
    schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "count": {"type": "integer", "minimum": 2},
            "optional": {"type": "boolean"},
        },
        "required": ["name", "count"],
    }
    assert example_from_schema(schema) == {"name": "example", "count": 2}


def test_prefers_const_enum_default_and_examples() -> None:
    assert example_from_schema({"const": "fixed"}) == "fixed"
    assert example_from_schema({"enum": ["a", "b"]}) == "a"
    assert example_from_schema({"default": 7}) == 7
    assert example_from_schema({"examples": ["sample"]}) == "sample"


def test_generates_common_json_schema_shapes() -> None:
    assert example_from_schema({"type": "number", "minimum": 1.5}) == 1.5
    assert example_from_schema({"type": "boolean"}) is True
    assert example_from_schema({"type": "array", "items": {"type": "string"}}) == ["example"]
    assert example_from_schema({"type": "null"}) is None
    assert example_from_schema({}) == "example"
