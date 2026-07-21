from __future__ import annotations

from pathlib import Path

from .analyzer import analyze
from .manifest import load_manifest
from .mcp_sandbox import discover_tools, execute_probe
from .models import ScanReport, ToolResult


def scan_manifest(path: str | Path) -> ScanReport:
    spec = load_manifest(Path(path))
    discovered = {tool.name: tool for tool in discover_tools(spec)}
    missing = sorted(set(spec.probes) - set(discovered))
    if missing:
        raise ValueError(f"Probe tools not exposed by MCP server: {', '.join(missing)}")

    results: list[ToolResult] = []
    for name, probe in spec.probes.items():
        tool = discovered[name]
        runs = execute_probe(spec, tool, probe)
        findings = analyze(tool.annotations, runs.first, runs.second)
        results.append(
            ToolResult(
                name=tool.name,
                description=tool.description,
                annotations=tool.annotations,
                first_run=runs.first,
                second_run=runs.second,
                findings=findings,
            )
        )
    return ScanReport(
        manifest=str(spec.manifest),
        server_name=spec.name,
        protocol_version=spec.protocol_version,
        results=tuple(results),
    )
