from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from effectlint.scanner import scan_manifest

ROOT = Path(__file__).resolve().parents[1]
NODE_MANIFEST = ROOT / "examples" / "node_server" / "effectlint.json"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_generic_stdio_supports_node_servers() -> None:
    report = scan_manifest(NODE_MANIFEST)
    assert report.capabilities["transport"] == "stdio"
    assert report.results[0].active_findings[0].code == "READ_ONLY_VIOLATION"
