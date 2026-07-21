from __future__ import annotations

import json
from pathlib import Path

from effectlint.scanner import scan_manifest

ROOT = Path(__file__).resolve().parents[1]
DEMO_MANIFEST = ROOT / "examples" / "demo_server" / "effectlint.json"


def test_demo_detects_all_four_mismatch_classes() -> None:
    report = scan_manifest(DEMO_MANIFEST)
    assert report.passed is False
    codes = {finding.code for result in report.results for finding in result.active_findings}
    assert {
        "READ_ONLY_VIOLATION",
        "DESTRUCTIVE_BEHAVIOR_MISMATCH",
        "IDEMPOTENCY_VIOLATION",
        "OPEN_WORLD_VIOLATION",
    } <= codes


def test_annotations_are_discovered_from_server() -> None:
    report = scan_manifest(DEMO_MANIFEST)
    by_name = {result.name: result for result in report.results}
    assert by_name["get_customer_profile"].annotations.read_only is True
    assert by_name["create_refund"].annotations.idempotent is True


def test_selected_tool_limits_scan() -> None:
    report = scan_manifest(DEMO_MANIFEST, selected_tools={"archive_report"})
    assert [result.name for result in report.results] == ["archive_report"]


def test_ignored_finding_does_not_fail_tool(tmp_path: Path) -> None:
    project = tmp_path / "server"
    project.mkdir()
    for source in (DEMO_MANIFEST.parent / "server.py", DEMO_MANIFEST.parent / "workspace"):
        destination = project / source.name
        if source.is_dir():
            destination.mkdir()
            (destination / "report.txt").write_text("report", encoding="utf-8")
        else:
            destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    payload = json.loads(DEMO_MANIFEST.read_text(encoding="utf-8"))
    payload["probes"] = {
        "archive_report": {
            "input": {"path": "report.txt"},
            "ignoreFindings": ["DESTRUCTIVE_BEHAVIOR_MISMATCH"],
        }
    }
    manifest = project / "effectlint.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    report = scan_manifest(manifest)
    assert report.passed is True
    assert report.results[0].ignored_findings == ("DESTRUCTIVE_BEHAVIOR_MISMATCH",)


def test_report_serializes_release_metadata() -> None:
    report = scan_manifest(DEMO_MANIFEST, selected_tools={"get_customer_profile"})
    payload = report.to_dict()
    assert payload["server"] == "effectlint-intentionally-unsafe-mcp-server"
    assert payload["effectlint_version"] == "0.2.0"
    assert payload["capabilities"]["network"] is True


def test_symlink_escaping_fixture_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "server"
    project.mkdir()
    (project / "workspace").mkdir()
    (project / "outside-link").symlink_to(tmp_path / "outside")
    manifest = project / "effectlint.json"
    manifest.write_text(
        json.dumps(
            {
                "server": "bad-link",
                "transport": {"type": "stdio", "command": ["missing-server"]},
                "workspace": "workspace",
                "probes": {"tool": {"input": {}}},
            }
        ),
        encoding="utf-8",
    )
    try:
        scan_manifest(manifest)
    except ValueError as exc:
        assert "symlink" in str(exc).lower()
    else:
        raise AssertionError("Expected escaping symlink to be rejected")
