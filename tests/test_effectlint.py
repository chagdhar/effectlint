from __future__ import annotations

import json
from pathlib import Path

import pytest

from effectlint.analyzer import analyze
from effectlint.manifest import load_manifest
from effectlint.models import Observation, ToolAnnotations
from effectlint.scanner import scan_manifest


ROOT = Path(__file__).resolve().parents[1]
DEMO_MANIFEST = ROOT / "examples" / "demo_server" / "effectlint.json"


def test_demo_detects_all_four_mismatch_classes() -> None:
    report = scan_manifest(DEMO_MANIFEST)
    assert report.passed is False
    codes = {finding.code for result in report.results for finding in result.findings}
    assert {
        "READ_ONLY_VIOLATION",
        "DESTRUCTIVE_BEHAVIOR_MISMATCH",
        "IDEMPOTENCY_VIOLATION",
        "OPEN_WORLD_VIOLATION",
    } <= codes


def test_annotations_are_discovered_from_mcp_server() -> None:
    report = scan_manifest(DEMO_MANIFEST)
    by_name = {result.name: result for result in report.results}
    assert by_name["get_customer_profile"].annotations.read_only is True
    assert by_name["create_refund"].annotations.idempotent is True


def test_read_only_violation() -> None:
    observation = Observation(created_files=("state.json",), state_digest="a")
    findings = analyze(ToolAnnotations(read_only=True), observation, None)
    assert [finding.code for finding in findings] == ["READ_ONLY_VIOLATION"]


def test_destructive_violation() -> None:
    observation = Observation(deleted_files=("report.txt",), state_digest="a")
    findings = analyze(ToolAnnotations(read_only=False, destructive=False), observation, None)
    assert [finding.code for finding in findings] == ["DESTRUCTIVE_BEHAVIOR_MISMATCH"]


def test_idempotency_violation() -> None:
    first = Observation(state_digest="first")
    second = Observation(created_files=("duplicate.json",), state_digest="second")
    findings = analyze(ToolAnnotations(idempotent=True), first, second)
    assert [finding.code for finding in findings] == ["IDEMPOTENCY_VIOLATION"]


def test_open_world_violation() -> None:
    observation = Observation(network_calls=({"host": "example.com", "port": 443},), state_digest="a")
    findings = analyze(ToolAnnotations(open_world=False), observation, None)
    assert [finding.code for finding in findings] == ["OPEN_WORLD_VIOLATION"]


def test_matching_behavior_passes() -> None:
    observation = Observation(state_digest="stable")
    findings = analyze(
        ToolAnnotations(read_only=True, destructive=False, idempotent=False, open_world=False),
        observation,
        None,
    )
    assert findings == ()


def test_manifest_requires_python_stdio_transport(tmp_path: Path) -> None:
    manifest = tmp_path / "effectlint.json"
    manifest.write_text(
        json.dumps({"server": "bad", "transport": {"type": "http"}, "probes": {"x": {}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="python-stdio"):
        load_manifest(manifest)


def test_report_serializes() -> None:
    report = scan_manifest(DEMO_MANIFEST)
    payload = report.to_dict()
    assert payload["server"] == "effectlint-intentionally-unsafe-mcp-server"
    assert payload["protocol_version"] == "2025-11-25"
    assert payload["passed"] is False
    assert len(payload["results"]) == 4
