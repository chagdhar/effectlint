from __future__ import annotations

import json
import shutil
from pathlib import Path

from effectlint.cli import main

ROOT = Path(__file__).resolve().parents[1]
DEMO_MANIFEST = ROOT / "examples" / "demo_server" / "effectlint.json"


def test_scan_exit_codes_and_json_output(tmp_path: Path) -> None:
    output = tmp_path / "report.json"
    assert (
        main(
            [
                "scan",
                str(DEMO_MANIFEST),
                "--tool",
                "archive_report",
                "--format",
                "json",
                "--output",
                str(output),
            ]
        )
        == 1
    )
    assert json.loads(output.read_text(encoding="utf-8"))["passed"] is False
    assert main(["scan", str(DEMO_MANIFEST), "--tool", "archive_report", "--fail-on", "never"]) == 0


def test_inspect_prints_tools(capsys: object) -> None:
    assert main(["inspect", str(DEMO_MANIFEST)]) == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "get_customer_profile" in captured.out


def test_init_generates_probe_manifest(tmp_path: Path) -> None:
    project = tmp_path / "project"
    shutil.copytree(DEMO_MANIFEST.parent, project)
    output = project / "generated.json"
    assert (
        main(
            [
                "init",
                "--python-script",
                str(project / "server.py"),
                "--workspace",
                str(project / "workspace"),
                "--name",
                "generated-server",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert "create_refund" in payload["probes"]
    assert payload["probes"]["create_refund"]["input"] == {
        "payment_id": "example",
        "amount": 1,
    }


def test_version_and_demo_commands(capsys: object) -> None:
    assert main(["version"]) == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert captured.out.strip() == "0.2.0"
    assert main(["demo"]) == 0
    assert main(["demo", "--strict"]) == 1


def test_inspect_json_and_sarif_output(tmp_path: Path, capsys: object) -> None:
    assert main(["inspect", str(DEMO_MANIFEST), "--format", "json"]) == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert json.loads(captured.out)["server"] == "effectlint-intentionally-unsafe-mcp-server"

    output = tmp_path / "report.sarif"
    assert (
        main(
            [
                "scan",
                str(DEMO_MANIFEST),
                "--tool",
                "archive_report",
                "--format",
                "sarif",
                "--output",
                str(output),
            ]
        )
        == 1
    )
    assert json.loads(output.read_text(encoding="utf-8"))["version"] == "2.1.0"


def test_invalid_manifest_returns_configuration_exit_code(tmp_path: Path, capsys: object) -> None:
    missing = tmp_path / "missing.json"
    assert main(["scan", str(missing)]) == 2
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "Manifest not found" in captured.err


def test_validate_command_and_generated_schema_reference(tmp_path: Path, capsys: object) -> None:
    assert main(["validate", str(DEMO_MANIFEST)]) == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "Valid EffectLint manifest" in captured.out

    project = tmp_path / "project"
    shutil.copytree(DEMO_MANIFEST.parent, project)
    output = project / "generated-with-schema.json"
    assert (
        main(
            [
                "init",
                "--python-script",
                str(project / "server.py"),
                "--workspace",
                str(project / "workspace"),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["$schema"].endswith("schemas/effectlint.schema.json")
