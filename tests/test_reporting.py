from __future__ import annotations

import io
import json
from pathlib import Path

from effectlint.reporting import render_json, render_sarif, render_text
from effectlint.scanner import scan_manifest

ROOT = Path(__file__).resolve().parents[1]
DEMO_MANIFEST = ROOT / "examples" / "demo_server" / "effectlint.json"


def test_text_report_has_summary() -> None:
    report = scan_manifest(DEMO_MANIFEST, selected_tools={"archive_report"})
    stream = io.StringIO()
    render_text(report, stream)
    assert "Result: FAIL" in stream.getvalue()
    assert "DESTRUCTIVE_BEHAVIOR_MISMATCH" in stream.getvalue()


def test_json_report_is_valid() -> None:
    report = scan_manifest(DEMO_MANIFEST, selected_tools={"archive_report"})
    stream = io.StringIO()
    render_json(report, stream)
    assert json.loads(stream.getvalue())["passed"] is False


def test_sarif_report_is_valid() -> None:
    report = scan_manifest(DEMO_MANIFEST, selected_tools={"archive_report"})
    stream = io.StringIO()
    render_sarif(report, stream)
    payload = json.loads(stream.getvalue())
    assert payload["version"] == "2.1.0"
    assert payload["runs"][0]["results"][0]["ruleId"] == "DESTRUCTIVE_BEHAVIOR_MISMATCH"
