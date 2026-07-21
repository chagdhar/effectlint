from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ToolAnnotations:
    read_only: bool | None = None
    destructive: bool | None = None
    idempotent: bool | None = None
    open_world: bool | None = None

    @classmethod
    def from_mapping(cls, value: dict[str, Any] | None) -> "ToolAnnotations":
        value = value or {}
        return cls(
            read_only=_optional_bool(value, "readOnlyHint"),
            destructive=_optional_bool(value, "destructiveHint"),
            idempotent=_optional_bool(value, "idempotentHint"),
            open_world=_optional_bool(value, "openWorldHint"),
        )

    def to_mcp_mapping(self) -> dict[str, bool | None]:
        return {
            "readOnlyHint": self.read_only,
            "destructiveHint": self.destructive,
            "idempotentHint": self.idempotent,
            "openWorldHint": self.open_world,
        }


@dataclass(frozen=True)
class ProbeSpec:
    input: dict[str, Any]
    timeout_seconds: float = 5.0


@dataclass(frozen=True)
class ServerSpec:
    name: str
    manifest: Path
    script: Path
    workspace: Path
    protocol_version: str
    probes: dict[str, ProbeSpec]


@dataclass(frozen=True)
class DiscoveredTool:
    name: str
    description: str
    annotations: ToolAnnotations


@dataclass(frozen=True)
class FileState:
    digest: str
    size: int


@dataclass(frozen=True)
class DatabaseTableState:
    row_count: int
    digest: str


@dataclass(frozen=True)
class Observation:
    created_files: tuple[str, ...] = ()
    modified_files: tuple[str, ...] = ()
    deleted_files: tuple[str, ...] = ()
    database_changes: tuple[dict[str, Any], ...] = ()
    network_calls: tuple[dict[str, Any], ...] = ()
    stdout: str = ""
    stderr: str = ""
    return_value: Any = None
    state_digest: str = ""

    @property
    def has_mutation(self) -> bool:
        return bool(
            self.created_files
            or self.modified_files
            or self.deleted_files
            or self.database_changes
        )

    @property
    def has_destructive_effect(self) -> bool:
        if self.deleted_files:
            return True
        return any(change.get("kind") in {"rows_removed", "table_removed"} for change in self.database_changes)


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    message: str
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    name: str
    description: str
    annotations: ToolAnnotations
    first_run: Observation
    second_run: Observation | None
    findings: tuple[Finding, ...]

    @property
    def passed(self) -> bool:
        return not any(finding.severity == "error" for finding in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return _convert(asdict(self)) | {"passed": self.passed}


@dataclass(frozen=True)
class ScanReport:
    manifest: str
    server_name: str
    protocol_version: str
    results: tuple[ToolResult, ...]

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)

    @property
    def finding_count(self) -> int:
        return sum(len(result.findings) for result in self.results)

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest": self.manifest,
            "server": self.server_name,
            "protocol_version": self.protocol_version,
            "passed": self.passed,
            "finding_count": self.finding_count,
            "results": [result.to_dict() for result in self.results],
        }


def _optional_bool(value: dict[str, Any], key: str) -> bool | None:
    raw = value.get(key)
    if raw is None:
        return None
    if not isinstance(raw, bool):
        raise ValueError(f"{key} must be true, false, or omitted")
    return raw


def _convert(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {key: _convert(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_convert(item) for item in value]
    return value
