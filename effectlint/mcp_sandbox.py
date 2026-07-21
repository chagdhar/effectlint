from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .mcp_client import (
    MCPClient,
    MCPClientError,
    StdioMCPClient,
    StreamableHttpMCPClient,
)
from .models import DiscoveredTool, Observation, ProbeSpec, ServerSpec, ToolAnnotations
from .snapshots import (
    diff_databases,
    diff_files,
    snapshot_databases,
    snapshot_files,
    state_digest,
)

SAFE_ENVIRONMENT_KEYS = {
    "PATH",
    "HOME",
    "USERPROFILE",
    "SYSTEMROOT",
    "WINDIR",
    "TMP",
    "TEMP",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "PYTHONIOENCODING",
}


@dataclass(frozen=True)
class ProbeRuns:
    first: Observation
    second: Observation | None


@dataclass
class _Runtime:
    temp: tempfile.TemporaryDirectory[str] | None
    root: Path
    workspace: Path | None
    command: tuple[str, ...]
    environment: dict[str, str]
    network_log: Path | None
    network_observed: bool

    def __enter__(self) -> _Runtime:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self.temp is not None:
            self.temp.cleanup()


def discover_tools(spec: ServerSpec) -> tuple[DiscoveredTool, ...]:
    with (
        _runtime(spec) as runtime,
        _client(
            spec,
            runtime,
            timeout_seconds=spec.settings.timeout_seconds,
        ) as client,
    ):
        client.initialize()
        raw_tools = client.list_tools()
    discovered: list[DiscoveredTool] = []
    for raw in raw_tools:
        name = raw.get("name")
        if not isinstance(name, str) or not name:
            continue
        input_schema = raw.get("inputSchema", {})
        if not isinstance(input_schema, dict):
            input_schema = {}
        annotations = raw.get("annotations")
        if annotations is not None and not isinstance(annotations, dict):
            raise ValueError(f"Tool {name!r} returned non-object annotations")
        discovered.append(
            DiscoveredTool(
                name=name,
                description=str(raw.get("description", "")),
                input_schema=input_schema,
                annotations=ToolAnnotations.from_mapping(annotations),
            )
        )
    return tuple(discovered)


def execute_probe(spec: ServerSpec, tool: DiscoveredTool, probe: ProbeSpec) -> ProbeRuns:
    with _runtime(spec) as runtime, _client(spec, runtime, probe.timeout_seconds) as client:
        client.initialize()
        before_files, before_databases, state_observed = _snapshot(runtime.workspace, spec)
        first_started = time.monotonic()
        first_result, first_error = _call_tool(client, tool.name, probe.input)
        first_duration = (time.monotonic() - first_started) * 1000
        after_first_files, after_first_databases, _ = _snapshot(runtime.workspace, spec)
        first_network = _read_network_calls(runtime.network_log)
        first = _observation(
            before_files,
            before_databases,
            after_first_files,
            after_first_databases,
            first_result,
            first_error,
            client.stderr,
            client.stderr_truncated,
            first_network,
            state_observed,
            runtime.network_observed,
            first_duration,
        )

        second = None
        if tool.annotations.idempotent is True and first_error is None:
            prior_network_count = len(_read_network_lines(runtime.network_log))
            second_started = time.monotonic()
            second_result, second_error = _call_tool(client, tool.name, probe.input)
            second_duration = (time.monotonic() - second_started) * 1000
            after_second_files, after_second_databases, _ = _snapshot(runtime.workspace, spec)
            second_network = _read_network_calls(
                runtime.network_log,
                start=prior_network_count,
            )
            second = _observation(
                after_first_files,
                after_first_databases,
                after_second_files,
                after_second_databases,
                second_result,
                second_error,
                client.stderr,
                client.stderr_truncated,
                second_network,
                state_observed,
                runtime.network_observed,
                second_duration,
            )
        return ProbeRuns(first=first, second=second)


def _call_tool(
    client: MCPClient,
    name: str,
    arguments: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        result = client.call_tool(name, arguments)
    except MCPClientError as exc:
        return None, str(exc)
    if result.get("isError") is True:
        return result, _tool_error_text(result)
    return result, None


def _tool_error_text(result: dict[str, Any]) -> str:
    content = result.get("content")
    if isinstance(content, list):
        texts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    texts.append(text)
        if texts:
            return "; ".join(texts)
    return "MCP tool returned isError=true"


def _runtime(spec: ServerSpec) -> _Runtime:
    if spec.transport.type == "streamable-http":
        return _Runtime(
            temp=None,
            root=spec.root,
            workspace=spec.workspace,
            command=(),
            environment={},
            network_log=None,
            network_observed=False,
        )

    _reject_symlinks(spec.root)
    temp = tempfile.TemporaryDirectory(prefix="effectlint-mcp-")
    root = Path(temp.name) / "server"
    shutil.copytree(
        spec.root,
        root,
        symlinks=True,
        ignore=shutil.ignore_patterns(*spec.settings.exclude_patterns),
    )
    if spec.workspace is None:
        raise ValueError("stdio transports require a workspace")
    workspace_relative = spec.workspace.relative_to(spec.root)
    workspace = root / workspace_relative
    workspace.mkdir(parents=True, exist_ok=True)
    network_log = Path(temp.name) / "network.jsonl"
    environment = _build_environment(
        spec,
        workspace,
        network_log,
        Path(temp.name) / "home",
    )
    command, network_observed = _build_command(spec, root)
    return _Runtime(
        temp=temp,
        root=root,
        workspace=workspace,
        command=command,
        environment=environment,
        network_log=network_log,
        network_observed=network_observed,
    )


def _reject_symlinks(root: Path) -> None:
    resolved_root = root.resolve()
    for path in root.rglob("*"):
        if not path.is_symlink():
            continue
        raw_target = Path(os.readlink(path))
        if raw_target.is_absolute():
            raise ValueError(f"Absolute symlinks are not supported in scan fixtures: {path}")
        resolved_target = path.resolve(strict=False)
        try:
            resolved_target.relative_to(resolved_root)
        except ValueError as exc:
            raise ValueError(f"Symlink escapes the scan fixture: {path}") from exc


def _build_environment(
    spec: ServerSpec,
    workspace: Path,
    network_log: Path,
    temp_home: Path,
) -> dict[str, str]:
    if spec.settings.inherit_environment:
        environment = os.environ.copy()
    else:
        environment = {
            key: value for key, value in os.environ.items() if key in SAFE_ENVIRONMENT_KEYS
        }
    temp_home.mkdir(parents=True, exist_ok=True)
    environment["HOME"] = str(temp_home)
    environment["USERPROFILE"] = str(temp_home)
    environment["EFFECTLINT_WORKSPACE"] = str(workspace)
    environment["EFFECTLINT_NETWORK_LOG"] = str(network_log)
    environment["PYTHONIOENCODING"] = "utf-8"
    package_root = str(Path(__file__).resolve().parents[1])
    existing_pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        package_root
        if not existing_pythonpath
        else os.pathsep.join((package_root, existing_pythonpath))
    )
    environment.update(spec.transport.environment)
    return environment


def _build_command(spec: ServerSpec, copied_root: Path) -> tuple[tuple[str, ...], bool]:
    if spec.workspace is None:
        raise ValueError("stdio transports require a workspace")
    workspace = copied_root / spec.workspace.relative_to(spec.root)
    expanded = tuple(
        token.replace("{python}", sys.executable)
        .replace("{manifestDir}", str(copied_root))
        .replace("{workspace}", str(workspace))
        for token in spec.transport.command
    )
    if spec.transport.instrumentation != "python":
        return expanded, False
    if not expanded or Path(expanded[0]).name not in {
        Path(sys.executable).name,
        "python",
        "python3",
        "python.exe",
    }:
        raise ValueError(
            "Python instrumentation requires transport.command to start with {python} or python"
        )
    target = expanded[1:]
    if not target:
        raise ValueError("Python instrumentation requires a script or -m module target")
    command = (
        sys.executable,
        "-m",
        "effectlint.mcp_bootstrap",
        "--network-mode",
        spec.settings.network_mode,
        "--",
        *target,
    )
    return command, spec.settings.network_mode != "off"


def _client(spec: ServerSpec, runtime: _Runtime, timeout_seconds: float) -> MCPClient:
    if spec.transport.type == "streamable-http":
        assert spec.transport.url is not None
        return StreamableHttpMCPClient(
            url=spec.transport.url,
            headers=spec.transport.headers,
            protocol_version=spec.protocol_version,
            timeout_seconds=timeout_seconds,
            max_output_bytes=spec.settings.max_output_bytes,
        )
    return StdioMCPClient(
        command=runtime.command,
        cwd=runtime.root,
        environment=runtime.environment,
        protocol_version=spec.protocol_version,
        timeout_seconds=timeout_seconds,
        max_output_bytes=spec.settings.max_output_bytes,
    )


def _snapshot(
    workspace: Path | None,
    spec: ServerSpec,
) -> tuple[dict[str, Any], dict[str, Any], bool]:
    if workspace is None:
        return {}, {}, False
    workspace.mkdir(parents=True, exist_ok=True)
    return (
        snapshot_files(workspace, spec.settings),
        snapshot_databases(workspace, spec.settings),
        True,
    )


def _observation(
    before_files: dict[str, Any],
    before_databases: dict[str, Any],
    after_files: dict[str, Any],
    after_databases: dict[str, Any],
    result: Any,
    tool_error: str | None,
    stderr: str,
    stderr_truncated: bool,
    network_calls: tuple[dict[str, Any], ...],
    state_observed: bool,
    network_observed: bool,
    duration_ms: float,
) -> Observation:
    created, modified, deleted = diff_files(before_files, after_files)
    database_changes = diff_databases(before_databases, after_databases)
    digest = state_digest(after_files, after_databases) if state_observed else ""
    return Observation(
        created_files=created,
        modified_files=modified,
        deleted_files=deleted,
        database_changes=database_changes,
        network_calls=network_calls,
        state_observed=state_observed,
        network_observed=network_observed,
        stderr=stderr.strip(),
        stderr_truncated=stderr_truncated,
        return_value=result,
        tool_error=tool_error,
        state_digest=digest,
        duration_ms=duration_ms,
    )


def _read_network_lines(path: Path | None) -> list[str]:
    if path is None or not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _read_network_calls(
    path: Path | None,
    start: int = 0,
) -> tuple[dict[str, Any], ...]:
    records: list[dict[str, Any]] = []
    for line in _read_network_lines(path)[start:]:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            records.append(record)
    unique = {(str(record.get("host")), record.get("port")): record for record in records}
    return tuple(unique[key] for key in sorted(unique, key=lambda item: (item[0], str(item[1]))))
