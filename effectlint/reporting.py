from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TextIO

from .models import ScanReport

STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"


def render_text(report: ScanReport, stream: TextIO) -> None:
    title = f"EffectLint scan: {report.server_name}"
    stream.write(title + "\n")
    stream.write("=" * len(title) + "\n")
    stream.write(
        f"EffectLint {report.effectlint_version} · MCP {report.protocol_version} · "
        f"{report.duration_ms:.0f} ms\n\n"
    )

    for result in report.results:
        status = STATUS_PASS if result.passed else STATUS_FAIL
        stream.write(f"[{status}] {result.name}\n")
        if result.description:
            stream.write(f"  {result.description}\n")
        annotations = result.annotations.to_mcp_mapping()
        declared = (
            ", ".join(
                f"{key}={str(value).lower()}"
                for key, value in annotations.items()
                if value is not None and key != "title"
            )
            or "no behavior annotations"
        )
        stream.write(f"  Declared: {declared}\n")
        stream.write(f"  Observed: {_observed_text(result)}\n")

        if result.active_findings:
            for finding in result.active_findings:
                stream.write(f"  - {finding.severity.upper()} {finding.code}: {finding.message}\n")
        else:
            stream.write("  - behavior matches declared annotations\n")
        if result.ignored_findings:
            stream.write(f"  Ignored: {', '.join(result.ignored_findings)}\n")
        stream.write("\n")

    overall = STATUS_PASS if report.passed else STATUS_FAIL
    failed_tools = sum(1 for result in report.results if not result.passed)
    stream.write(
        f"Result: {overall} — {failed_tools}/{len(report.results)} tools failed, "
        f"{report.finding_count} active findings\n"
    )
    if not report.capabilities.get("network"):
        stream.write(
            "Note: network behavior was not observable for this transport configuration.\n"
        )


def render_json(report: ScanReport, stream: TextIO) -> None:
    json.dump(report.to_dict(), stream, indent=2, sort_keys=True)
    stream.write("\n")


def render_sarif(report: ScanReport, stream: TextIO) -> None:
    rules: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    for tool in report.results:
        for finding in tool.active_findings:
            rules.setdefault(
                finding.code,
                {
                    "id": finding.code,
                    "name": finding.code,
                    "shortDescription": {"text": finding.message},
                    "help": {"text": finding.remediation or finding.message},
                },
            )
            result: dict[str, Any] = {
                "ruleId": finding.code,
                "level": _sarif_level(finding.severity),
                "message": {"text": f"{tool.name}: {finding.message}"},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": Path(report.manifest).name}
                        },
                        "logicalLocations": [{"name": tool.name, "kind": "function"}],
                    }
                ],
                "properties": {"tool": tool.name, "evidence": finding.evidence},
            }
            results.append(result)
    payload = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "EffectLint",
                        "version": report.effectlint_version,
                        "informationUri": "https://github.com/chagdhar/effectlint",
                        "rules": list(rules.values()),
                    }
                },
                "results": results,
            }
        ],
    }
    json.dump(payload, stream, indent=2, sort_keys=True)
    stream.write("\n")


def render_discovery_text(server_name: str, tools: list[dict[str, Any]], stream: TextIO) -> None:
    stream.write(f"MCP tools: {server_name}\n")
    stream.write("=" * (11 + len(server_name)) + "\n\n")
    for tool in tools:
        stream.write(f"- {tool['name']}\n")
        if tool.get("description"):
            stream.write(f"  {tool['description']}\n")
        annotations = tool.get("annotations", {})
        declared = (
            ", ".join(
                f"{key}={str(value).lower()}"
                for key, value in annotations.items()
                if value is not None and key != "title"
            )
            or "no behavior annotations"
        )
        stream.write(f"  {declared}\n")


def _observed_text(result: Any) -> str:
    observed: list[str] = []
    first = result.first_run
    if first.created_files:
        observed.append(f"created {', '.join(first.created_files)}")
    if first.modified_files:
        observed.append(f"modified {', '.join(first.modified_files)}")
    if first.deleted_files:
        observed.append(f"deleted {', '.join(first.deleted_files)}")
    if first.database_changes:
        observed.extend(_format_database_changes(first.database_changes))
    if first.network_calls:
        destinations = ", ".join(
            f"{call.get('host')}:{call.get('port')}" for call in first.network_calls
        )
        observed.append(f"opened network connection to {destinations}")
    if result.second_run is not None and result.second_run.state_digest != first.state_digest:
        observed.append("second identical call changed state again")
    if first.tool_error:
        observed.append(f"tool error: {first.tool_error}")
    if observed:
        return "; ".join(observed)
    if not first.state_observed:
        return "persistent state not observable"
    return "no persistent side effects"


def _format_database_changes(changes: tuple[dict[str, object], ...]) -> list[str]:
    output: list[str] = []
    for change in changes:
        database = change.get("database")
        table = change.get("table")
        before_rows = change.get("before_rows")
        after_rows = change.get("after_rows")
        output.append(f"changed {database}:{table} rows {before_rows}→{after_rows}")
    return output


def _sarif_level(severity: str) -> str:
    return {"error": "error", "warning": "warning", "note": "note"}.get(severity, "note")
