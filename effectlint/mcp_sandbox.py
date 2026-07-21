from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .mcp_client import MCPClientError, StdioMCPClient
from .models import DiscoveredTool, Observation, ProbeSpec, ServerSpec, ToolAnnotations
from .snapshots import diff_databases, diff_files, snapshot_databases, snapshot_files, state_digest


@dataclass(frozen=True)
class ProbeRuns:
    first: Observation
    second: Observation | None


def discover_tools(spec: ServerSpec) -> tuple[DiscoveredTool, ...]:
    with _fixture_copy(spec) as copied:
        with _client(copied, timeout_seconds=5.0, network_index=0) as client:
            client.initialize()
            raw_tools = client.list_tools()
    discovered: list[DiscoveredTool] = []
    for raw in raw_tools:
        name = raw.get("name")
        if not isinstance(name, str) or not name:
            continue
        discovered.append(
            DiscoveredTool(
                name=name,
                description=str(raw.get("description", "")),
                annotations=ToolAnnotations.from_mapping(raw.get("annotations")),
            )
        )
    return tuple(discovered)


def execute_probe(spec: ServerSpec, tool: DiscoveredTool, probe: ProbeSpec) -> ProbeRuns:
    with _fixture_copy(spec) as copied:
        with _client(copied, probe.timeout_seconds, network_index=1) as client:
            client.initialize()
            before_files = snapshot_files(copied.workspace)
            before_databases = snapshot_databases(copied.workspace)
            first_result = client.call_tool(tool.name, probe.input)
            after_first_files = snapshot_files(copied.workspace)
            after_first_databases = snapshot_databases(copied.workspace)
            first = _observation(
                before_files,
                before_databases,
                after_first_files,
                after_first_databases,
                copied.network_logs[1],
                first_result,
                client.stderr,
            )

            second = None
            if tool.annotations.idempotent is True:
                copied.network_logs[2].unlink(missing_ok=True)
                # The running server uses one log file. Record the current calls so
                # the second observation can expose only new destinations.
                prior_network = _read_network_calls(copied.network_logs[1])
                second_result = client.call_tool(tool.name, probe.input)
                after_second_files = snapshot_files(copied.workspace)
                after_second_databases = snapshot_databases(copied.workspace)
                all_network = _read_network_calls(copied.network_logs[1])
                second_network = tuple(call for call in all_network if call not in prior_network)
                second = _observation(
                    after_first_files,
                    after_first_databases,
                    after_second_files,
                    after_second_databases,
                    None,
                    second_result,
                    client.stderr,
                    network_calls=second_network,
                )
            return ProbeRuns(first=first, second=second)


@dataclass
class _CopiedFixture:
    temp: tempfile.TemporaryDirectory[str]
    root: Path
    script: Path
    workspace: Path
    protocol_version: str
    network_logs: dict[int, Path]

    def __enter__(self) -> "_CopiedFixture":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.temp.cleanup()


def _fixture_copy(spec: ServerSpec) -> _CopiedFixture:
    temp = tempfile.TemporaryDirectory(prefix="effectlint-mcp-")
    root = Path(temp.name) / "fixture"
    shutil.copytree(spec.manifest.parent, root)
    script_relative = spec.script.relative_to(spec.manifest.parent)
    workspace_relative = spec.workspace.relative_to(spec.manifest.parent)
    return _CopiedFixture(
        temp=temp,
        root=root,
        script=root / script_relative,
        workspace=root / workspace_relative,
        protocol_version=spec.protocol_version,
        network_logs={
            0: Path(temp.name) / "network-discovery.jsonl",
            1: Path(temp.name) / "network-probe.jsonl",
            2: Path(temp.name) / "network-second.jsonl",
        },
    )


def _client(copied: _CopiedFixture, timeout_seconds: float, network_index: int) -> StdioMCPClient:
    return StdioMCPClient(
        script=copied.script,
        workspace=copied.workspace,
        network_log=copied.network_logs[network_index],
        protocol_version=copied.protocol_version,
        timeout_seconds=timeout_seconds,
    )


def _observation(
    before_files: dict[str, Any],
    before_databases: dict[str, Any],
    after_files: dict[str, Any],
    after_databases: dict[str, Any],
    network_log: Path | None,
    result: Any,
    stderr: str,
    network_calls: tuple[dict[str, Any], ...] | None = None,
) -> Observation:
    created, modified, deleted = diff_files(before_files, after_files)
    database_changes = diff_databases(before_databases, after_databases)
    if network_calls is None:
        network_calls = _read_network_calls(network_log) if network_log else ()
    return Observation(
        created_files=created,
        modified_files=modified,
        deleted_files=deleted,
        database_changes=database_changes,
        network_calls=network_calls,
        stderr=stderr.strip(),
        return_value=result,
        state_digest=state_digest(after_files, after_databases),
    )


def _read_network_calls(path: Path | None) -> tuple[dict[str, Any], ...]:
    if path is None or not path.exists():
        return ()
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    unique = {(str(record.get("host")), record.get("port")): record for record in records}
    return tuple(unique[key] for key in sorted(unique, key=lambda item: (item[0], str(item[1]))))
