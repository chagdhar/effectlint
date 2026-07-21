from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, cast

SEVERITY_ORDER = {"note": 0, "warning": 1, "error": 2}


@dataclass(frozen=True)
class ToolAnnotations:
    read_only: bool | None = None
    destructive: bool | None = None
    idempotent: bool | None = None
    open_world: bool | None = None
    title: str | None = None

    @classmethod
    def from_mapping(cls, value: dict[str, Any] | None) -> ToolAnnotations:
        value = value or {}
        title = value.get("title")
        if title is not None and not isinstance(title, str):
            raise ValueError("annotations.title must be a string or omitted")
        return cls(
            read_only=_optional_bool(value, "readOnlyHint"),
            destructive=_optional_bool(value, "destructiveHint"),
            idempotent=_optional_bool(value, "idempotentHint"),
            open_world=_optional_bool(value, "openWorldHint"),
            title=title,
        )

    def to_mcp_mapping(self) -> dict[str, bool | str | None]:
        return {
            "title": self.title,
            "readOnlyHint": self.read_only,
            "destructiveHint": self.destructive,
            "idempotentHint": self.idempotent,
            "openWorldHint": self.open_world,
        }


@dataclass(frozen=True)
class ProbeSpec:
    input: dict[str, Any]
    timeout_seconds: float = 5.0
    enabled: bool = True
    ignore_findings: tuple[str, ...] = ()


@dataclass(frozen=True)
class TransportSpec:
    type: str
    command: tuple[str, ...] = ()
    url: str | None = None
    instrumentation: str = "none"
    environment: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ScanSettings:
    timeout_seconds: float = 5.0
    max_file_bytes: int = 10 * 1024 * 1024
    max_database_rows: int = 10_000
    max_output_bytes: int = 1_000_000
    exclude_patterns: tuple[str, ...] = (
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    )
    network_mode: str = "block-external"
    inherit_environment: bool = False
    allow_remote: bool = False


@dataclass(frozen=True)
class ServerSpec:
    name: str
    manifest: Path
    root: Path
    workspace: Path | None
    protocol_version: str
    transport: TransportSpec
    probes: dict[str, ProbeSpec]
    settings: ScanSettings


@dataclass(frozen=True)
class DiscoveredTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: ToolAnnotations

    def to_dict(self) -> dict[str, Any]:
        return cast(dict[str, Any], _convert(asdict(self)))


@dataclass(frozen=True)
class FileState:
    digest: str
    size: int


@dataclass(frozen=True)
class DatabaseTableState:
    row_count: int
    digest: str
    truncated: bool = False


@dataclass(frozen=True)
class Observation:
    created_files: tuple[str, ...] = ()
    modified_files: tuple[str, ...] = ()
    deleted_files: tuple[str, ...] = ()
    database_changes: tuple[dict[str, Any], ...] = ()
    network_calls: tuple[dict[str, Any], ...] = ()
    state_observed: bool = True
    network_observed: bool = False
    stderr: str = ""
    stderr_truncated: bool = False
    return_value: Any = None
    tool_error: str | None = None
    state_digest: str = ""
    duration_ms: float = 0.0

    @property
    def has_mutation(self) -> bool:
        return bool(
            self.created_files or self.modified_files or self.deleted_files or self.database_changes
        )

    @property
    def has_destructive_effect(self) -> bool:
        if self.deleted_files:
            return True
        return any(
            change.get("kind") in {"rows_removed", "table_removed"}
            for change in self.database_changes
        )


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    message: str
    evidence: dict[str, Any] = field(default_factory=dict)
    remediation: str | None = None


@dataclass(frozen=True)
class ToolResult:
    name: str
    description: str
    annotations: ToolAnnotations
    first_run: Observation
    second_run: Observation | None
    findings: tuple[Finding, ...]
    ignored_findings: tuple[str, ...] = ()

    @property
    def active_findings(self) -> tuple[Finding, ...]:
        ignored = set(self.ignored_findings)
        return tuple(finding for finding in self.findings if finding.code not in ignored)

    @property
    def passed(self) -> bool:
        return not any(finding.severity == "error" for finding in self.active_findings)

    @property
    def status(self) -> str:
        if any(finding.code == "SCAN_ERROR" for finding in self.active_findings):
            return "error"
        return "pass" if self.passed else "fail"

    def to_dict(self) -> dict[str, Any]:
        payload = cast(dict[str, Any], _convert(asdict(self)))
        payload["active_findings"] = [_convert(asdict(finding)) for finding in self.active_findings]
        payload["passed"] = self.passed
        payload["status"] = self.status
        return payload


@dataclass(frozen=True)
class ScanReport:
    manifest: str
    server_name: str
    protocol_version: str
    effectlint_version: str
    started_at: str
    duration_ms: float
    results: tuple[ToolResult, ...]
    capabilities: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)

    @property
    def finding_count(self) -> int:
        return sum(len(result.active_findings) for result in self.results)

    def has_findings_at(self, minimum: str) -> bool:
        threshold = SEVERITY_ORDER[minimum]
        return any(
            SEVERITY_ORDER.get(finding.severity, 0) >= threshold
            for result in self.results
            for finding in result.active_findings
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest": self.manifest,
            "server": self.server_name,
            "protocol_version": self.protocol_version,
            "effectlint_version": self.effectlint_version,
            "started_at": self.started_at,
            "duration_ms": round(self.duration_ms, 3),
            "passed": self.passed,
            "finding_count": self.finding_count,
            "capabilities": _convert(self.capabilities),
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
