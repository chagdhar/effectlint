from __future__ import annotations

from typing import Any


def example_from_schema(schema: dict[str, Any]) -> Any:
    if "const" in schema:
        return schema["const"]
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        return enum[0]
    default = schema.get("default")
    if default is not None:
        return default
    examples = schema.get("examples")
    if isinstance(examples, list) and examples:
        return examples[0]

    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        schema_type = next((item for item in schema_type if item != "null"), "string")
    if schema_type == "object" or isinstance(schema.get("properties"), dict):
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if not isinstance(properties, dict):
            return {}
        names = required if isinstance(required, list) else list(properties)
        return {
            name: example_from_schema(properties[name])
            for name in names
            if isinstance(name, str) and isinstance(properties.get(name), dict)
        }
    if schema_type == "array":
        items = schema.get("items")
        return [example_from_schema(items)] if isinstance(items, dict) else []
    if schema_type == "integer":
        return int(schema.get("minimum", 1))
    if schema_type == "number":
        return float(schema.get("minimum", 1.0))
    if schema_type == "boolean":
        return True
    if schema_type == "null":
        return None
    return "example"
