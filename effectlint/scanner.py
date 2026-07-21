from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .analyzer import analyze, scan_error
from .manifest import load_manifest
from .mcp_sandbox import discover_tools, execute_probe
from .models import Observation, ScanReport, ToolResult


def scan_manifest(
    path: str | Path,
    *,
    selected_tools: set[str] | None = None,
) -> ScanReport:
    started = time.monotonic()
    started_at = datetime.now(UTC).isoformat()
    spec = load_manifest(Path(path))
    enabled_probes = {
        name: probe
        for name, probe in spec.probes.items()
        if probe.enabled and (selected_tools is None or name in selected_tools)
    }
    if not enabled_probes:
        raise ValueError("Manifest has no enabled probes to scan")

    discovered = {tool.name: tool for tool in discover_tools(spec)}
    missing = sorted(set(enabled_probes) - set(discovered))
    if missing:
        raise ValueError(f"Probe tools not exposed by MCP server: {', '.join(missing)}")

    results: list[ToolResult] = []
    for name, probe in enabled_probes.items():
        tool = discovered[name]
        try:
            runs = execute_probe(spec, tool, probe)
            findings = analyze(tool.annotations, runs.first, runs.second)
            first = runs.first
            second = runs.second
        except Exception as exc:  # keep one broken probe from hiding other results
            first = Observation(tool_error=str(exc), state_observed=False)
            second = None
            findings = scan_error(str(exc))
        results.append(
            ToolResult(
                name=tool.name,
                description=tool.description,
                annotations=tool.annotations,
                first_run=first,
                second_run=second,
                findings=findings,
                ignored_findings=probe.ignore_findings,
            )
        )

    duration_ms = (time.monotonic() - started) * 1000
    state_observed = spec.workspace is not None
    network_observed = (
        spec.transport.type == "stdio"
        and spec.transport.instrumentation == "python"
        and spec.settings.network_mode != "off"
    )
    return ScanReport(
        manifest=str(spec.manifest),
        server_name=spec.name,
        protocol_version=spec.protocol_version,
        effectlint_version=__version__,
        started_at=started_at,
        duration_ms=duration_ms,
        results=tuple(results),
        capabilities={
            "transport": spec.transport.type,
            "filesystem": state_observed,
            "sqlite": state_observed,
            "network": network_observed,
            "network_mode": spec.settings.network_mode,
            "sandbox": (
                "temporary-copy-plus-subprocess"
                if spec.transport.type == "stdio"
                else "external-http-server"
            ),
        },
    )
