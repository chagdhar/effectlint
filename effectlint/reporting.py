from __future__ import annotations

import json
from typing import TextIO

from .models import ScanReport


STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"


def render_text(report: ScanReport, stream: TextIO) -> None:
    title = f"EffectLint scan: {report.server_name}"
    stream.write(title + "\n")
    stream.write("=" * len(title) + "\n\n")

    for result in report.results:
        status = STATUS_PASS if result.passed else STATUS_FAIL
        stream.write(f"[{status}] {result.name}\n")
        if result.description:
            stream.write(f"  {result.description}\n")
        annotations = result.annotations.to_mcp_mapping()
        declared = ", ".join(
            f"{key}={str(value).lower()}"
            for key, value in annotations.items()
            if value is not None
        ) or "no annotations"
        stream.write(f"  Declared: {declared}\n")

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
        stream.write(f"  Observed: {'; '.join(observed) if observed else 'no persistent side effects'}\n")

        if result.findings:
            for finding in result.findings:
                stream.write(f"  - {finding.severity.upper()} {finding.code}: {finding.message}\n")
        else:
            stream.write("  - behavior matches declared annotations\n")
        stream.write("\n")

    overall = STATUS_PASS if report.passed else STATUS_FAIL
    failed_tools = sum(1 for result in report.results if not result.passed)
    stream.write(
        f"Result: {overall} — {failed_tools}/{len(report.results)} tools failed, "
        f"{report.finding_count} findings\n"
    )


def render_json(report: ScanReport, stream: TextIO) -> None:
    json.dump(report.to_dict(), stream, indent=2, sort_keys=True)
    stream.write("\n")


def _format_database_changes(changes: tuple[dict[str, object], ...]) -> list[str]:
    output: list[str] = []
    for change in changes:
        database = change.get("database")
        table = change.get("table")
        before_rows = change.get("before_rows")
        after_rows = change.get("after_rows")
        output.append(f"changed {database}:{table} rows {before_rows}→{after_rows}")
    return output
