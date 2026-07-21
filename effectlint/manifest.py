from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

from .models import ProbeSpec, ScanSettings, ServerSpec, TransportSpec

SUPPORTED_SCHEMA_VERSION = 1
SUPPORTED_INSTRUMENTATION = {"none", "python"}
SUPPORTED_NETWORK_MODES = {"block-external", "observe", "off"}
_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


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

    root = path.parent.resolve()
    schema_version = data.get("schemaVersion", 1)
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schemaVersion {schema_version!r}; expected {SUPPORTED_SCHEMA_VERSION}"
        )

    transport_data = data.get("transport")
    if not isinstance(transport_data, dict):
        raise ValueError("transport must be an object")
    transport = _parse_transport(transport_data)

    workspace = _parse_workspace(root, data.get("workspace"), transport.type)
    settings = _parse_settings(data.get("scan", {}))
    _validate_remote_target(transport, settings)

    raw_probes = data.get("probes", {})
    if not isinstance(raw_probes, dict):
        raise ValueError("probes must be an object")
    probes: dict[str, ProbeSpec] = {}
    for tool_name, raw in raw_probes.items():
        if not isinstance(tool_name, str) or not tool_name:
            raise ValueError("Probe tool names must be non-empty strings")
        if not isinstance(raw, dict):
            raise ValueError(f"Probe for {tool_name!r} must be an object")
        input_value = raw.get("input", {})
        if not isinstance(input_value, dict):
            raise ValueError(f"probes.{tool_name}.input must be an object")
        timeout_value = raw.get("timeoutSeconds", settings.timeout_seconds)
        if not isinstance(timeout_value, (int, float)) or timeout_value <= 0:
            raise ValueError(f"probes.{tool_name}.timeoutSeconds must be positive")
        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"probes.{tool_name}.enabled must be a boolean")
        ignored = raw.get("ignoreFindings", [])
        if not isinstance(ignored, list) or not all(isinstance(item, str) for item in ignored):
            raise ValueError(f"probes.{tool_name}.ignoreFindings must be an array of strings")
        probes[tool_name] = ProbeSpec(
            input=input_value,
            timeout_seconds=float(timeout_value),
            enabled=enabled,
            ignore_findings=tuple(ignored),
        )

    name_value = data.get("server")
    if isinstance(name_value, dict):
        name = _required_string(name_value, "name")
        protocol_version = str(name_value.get("protocolVersion", "2025-11-25"))
    else:
        name = _required_string(data, "server")
        protocol_version = str(data.get("protocolVersion", "2025-11-25"))

    return ServerSpec(
        name=name,
        manifest=path,
        root=root,
        workspace=workspace,
        protocol_version=protocol_version,
        transport=transport,
        probes=probes,
        settings=settings,
    )


def write_manifest(path: Path, payload: dict[str, Any], *, force: bool = False) -> None:
    path = path.resolve()
    if path.exists() and not force:
        raise ValueError(f"Refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def _parse_transport(value: dict[str, Any]) -> TransportSpec:
    transport_type = value.get("type")
    if transport_type == "python-stdio":
        script = _required_string(value, "script")
        return TransportSpec(
            type="stdio",
            command=("{python}", script),
            instrumentation="python",
        )

    if transport_type == "stdio":
        command = value.get("command")
        valid_command = (
            isinstance(command, list)
            and bool(command)
            and all(isinstance(item, str) and item for item in command)
        )
        if not valid_command:
            raise ValueError("transport.command must be a non-empty array of strings")
        instrumentation = value.get("instrumentation", "none")
        if instrumentation not in SUPPORTED_INSTRUMENTATION:
            allowed = ", ".join(sorted(SUPPORTED_INSTRUMENTATION))
            raise ValueError(f"transport.instrumentation must be one of: {allowed}")
        raw_environment = value.get("env", {})
        if not isinstance(raw_environment, dict) or not all(
            isinstance(key, str) and isinstance(item, str) for key, item in raw_environment.items()
        ):
            raise ValueError("transport.env must be an object containing string values")
        return TransportSpec(
            type="stdio",
            command=tuple(cast(list[str], command)),
            instrumentation=instrumentation,
            environment=dict(raw_environment),
        )

    if transport_type == "streamable-http":
        url = _required_string(value, "url")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("transport.url must be an absolute http or https URL")
        raw_headers = value.get("headers", {})
        if not isinstance(raw_headers, dict) or not all(
            isinstance(key, str) and isinstance(item, str) for key, item in raw_headers.items()
        ):
            raise ValueError("transport.headers must be an object containing string values")
        headers = {key: _expand_environment(item) for key, item in raw_headers.items()}
        return TransportSpec(type="streamable-http", url=url, headers=headers)

    raise ValueError(
        "transport.type must be 'stdio' or 'streamable-http' "
        "(legacy 'python-stdio' is also accepted)"
    )


def _parse_workspace(root: Path, value: Any, transport_type: str) -> Path | None:
    if value is None:
        if transport_type == "stdio":
            return _contained_path(root, "workspace", "workspace")
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("workspace must be a non-empty string or omitted")
    return _contained_path(root, value, "workspace")


def _parse_settings(value: Any) -> ScanSettings:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError("scan must be an object")

    network_mode = value.get("networkMode", "block-external")
    if network_mode not in SUPPORTED_NETWORK_MODES:
        allowed = ", ".join(sorted(SUPPORTED_NETWORK_MODES))
        raise ValueError(f"scan.networkMode must be one of: {allowed}")
    excludes = value.get("exclude", list(ScanSettings().exclude_patterns))
    if not isinstance(excludes, list) or not all(isinstance(item, str) for item in excludes):
        raise ValueError("scan.exclude must be an array of strings")
    inherit = value.get("inheritEnvironment", False)
    if not isinstance(inherit, bool):
        raise ValueError("scan.inheritEnvironment must be a boolean")
    allow_remote = value.get("allowRemote", False)
    if not isinstance(allow_remote, bool):
        raise ValueError("scan.allowRemote must be a boolean")

    return ScanSettings(
        timeout_seconds=_positive_number(value, "timeoutSeconds", 5.0),
        max_file_bytes=_positive_int(value, "maxFileBytes", 10 * 1024 * 1024),
        max_database_rows=_positive_int(value, "maxDatabaseRows", 10_000),
        max_output_bytes=_positive_int(value, "maxOutputBytes", 1_000_000),
        exclude_patterns=tuple(excludes),
        network_mode=network_mode,
        inherit_environment=inherit,
        allow_remote=allow_remote,
    )


def _validate_remote_target(transport: TransportSpec, settings: ScanSettings) -> None:
    if transport.type != "streamable-http" or settings.allow_remote:
        return
    assert transport.url is not None
    hostname = (urlparse(transport.url).hostname or "").lower()
    if hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError(
            "Remote HTTP scanning is disabled by default. Set scan.allowRemote=true only "
            "for a disposable test server you are authorized to invoke."
        )


def _expand_environment(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        resolved = os.environ.get(name)
        if resolved is None:
            raise ValueError(
                f"Environment variable {name!r} referenced by transport.headers is unset"
            )
        return resolved

    return _ENV_PATTERN.sub(replace, value)


def _contained_path(root: Path, value: str, field: str) -> Path:
    candidate = (root / value).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{field} must resolve inside the manifest directory") from exc
    return candidate


def _required_string(value: dict[str, Any], key: str) -> str:
    raw = value.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return raw.strip()


def _positive_number(value: dict[str, Any], key: str, default: float) -> float:
    raw = value.get(key, default)
    if not isinstance(raw, (int, float)) or isinstance(raw, bool) or raw <= 0:
        raise ValueError(f"scan.{key} must be positive")
    return float(raw)


def _positive_int(value: dict[str, Any], key: str, default: int) -> int:
    raw = value.get(key, default)
    if not isinstance(raw, int) or isinstance(raw, bool) or raw <= 0:
        raise ValueError(f"scan.{key} must be a positive integer")
    return raw
