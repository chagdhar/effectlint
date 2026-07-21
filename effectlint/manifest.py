from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import ProbeSpec, ServerSpec


def load_manifest(path: Path) -> ServerSpec:
    path = path.resolve()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Manifest not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("Manifest root must be a JSON object")

    transport = data.get("transport")
    if not isinstance(transport, dict) or transport.get("type") != "python-stdio":
        raise ValueError("transport.type must be 'python-stdio' in this MVP")
    script_value = _required_string(transport, "script")
    workspace_value = data.get("workspace", "workspace")
    if not isinstance(workspace_value, str) or not workspace_value:
        raise ValueError("workspace must be a non-empty string")

    raw_probes = data.get("probes")
    if not isinstance(raw_probes, dict) or not raw_probes:
        raise ValueError("Manifest must contain a non-empty probes object")
    probes: dict[str, ProbeSpec] = {}
    for tool_name, raw in raw_probes.items():
        if not isinstance(tool_name, str) or not tool_name:
            raise ValueError("Probe tool names must be non-empty strings")
        if not isinstance(raw, dict):
            raise ValueError(f"Probe for {tool_name!r} must be an object")
        input_value = raw.get("input", {})
        if not isinstance(input_value, dict):
            raise ValueError(f"probes.{tool_name}.input must be an object")
        timeout_value = raw.get("timeoutSeconds", 5)
        if not isinstance(timeout_value, (int, float)) or timeout_value <= 0:
            raise ValueError(f"probes.{tool_name}.timeoutSeconds must be positive")
        probes[tool_name] = ProbeSpec(input=input_value, timeout_seconds=float(timeout_value))

    return ServerSpec(
        name=_required_string(data, "server"),
        manifest=path,
        script=(path.parent / script_value).resolve(),
        workspace=(path.parent / workspace_value).resolve(),
        protocol_version=str(data.get("protocolVersion", "2025-11-25")),
        probes=probes,
    )


def _required_string(value: dict[str, Any], key: str) -> str:
    raw = value.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return raw.strip()
