from __future__ import annotations

import json
from pathlib import Path

import pytest

from effectlint.manifest import load_manifest, write_manifest


def write(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_loads_current_manifest(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "schemaVersion": 1,
            "server": {"name": "test", "protocolVersion": "2025-11-25"},
            "transport": {
                "type": "stdio",
                "command": ["{python}", "server.py"],
                "instrumentation": "python",
                "env": {"MODE": "test"},
            },
            "workspace": "workspace",
            "probes": {"tool": {"input": {"x": 1}, "ignoreFindings": ["A"]}},
        },
    )
    spec = load_manifest(manifest)
    assert spec.name == "test"
    assert spec.transport.command == ("{python}", "server.py")
    assert spec.transport.environment == {"MODE": "test"}
    assert spec.probes["tool"].ignore_findings == ("A",)


def test_legacy_python_stdio_manifest_is_supported(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "legacy",
            "transport": {"type": "python-stdio", "script": "server.py"},
            "workspace": "workspace",
            "probes": {"tool": {"input": {}}},
        },
    )
    spec = load_manifest(manifest)
    assert spec.transport.instrumentation == "python"
    assert spec.transport.command == ("{python}", "server.py")


def test_workspace_must_stay_inside_project(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "bad",
            "transport": {"type": "stdio", "command": ["server"]},
            "workspace": "../outside",
        },
    )
    with pytest.raises(ValueError, match="inside the manifest directory"):
        load_manifest(manifest)


def test_invalid_transport_environment_is_rejected(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "bad",
            "transport": {"type": "stdio", "command": ["server"], "env": {"X": 1}},
        },
    )
    with pytest.raises(ValueError, match="string values"):
        load_manifest(manifest)


def test_write_manifest_refuses_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "effectlint.json"
    write_manifest(path, {"server": "one"})
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        write_manifest(path, {"server": "two"})


def test_remote_http_requires_explicit_opt_in(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "remote",
            "transport": {"type": "streamable-http", "url": "https://example.com/mcp"},
            "probes": {},
        },
    )
    with pytest.raises(ValueError, match="Remote HTTP scanning is disabled"):
        load_manifest(manifest)


def test_http_headers_expand_explicit_environment_variables(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EFFECTLINT_TEST_TOKEN", "secret")
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "http",
            "transport": {
                "type": "streamable-http",
                "url": "http://127.0.0.1:9999/mcp",
                "headers": {"Authorization": "Bearer ${EFFECTLINT_TEST_TOKEN}"},
            },
            "probes": {},
        },
    )
    spec = load_manifest(manifest)
    assert spec.transport.headers["Authorization"] == "Bearer secret"


def test_invalid_manifest_shapes_are_rejected(tmp_path: Path) -> None:
    invalid_json = tmp_path / "invalid.json"
    invalid_json.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid JSON"):
        load_manifest(invalid_json)

    root_array = write(tmp_path / "array.json", [])
    with pytest.raises(ValueError, match="root must be"):
        load_manifest(root_array)

    bad_version = write(
        tmp_path / "version.json",
        {"schemaVersion": 99, "transport": {"type": "stdio", "command": ["x"]}},
    )
    with pytest.raises(ValueError, match="Unsupported schemaVersion"):
        load_manifest(bad_version)


def test_http_manifest_can_explicitly_allow_remote(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "remote",
            "transport": {"type": "streamable-http", "url": "https://example.com/mcp"},
            "scan": {"allowRemote": True},
            "probes": {},
        },
    )
    spec = load_manifest(manifest)
    assert spec.settings.allow_remote is True
    assert spec.workspace is None


def test_unset_http_header_environment_is_rejected(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "http",
            "transport": {
                "type": "streamable-http",
                "url": "http://127.0.0.1:9999/mcp",
                "headers": {"Authorization": "Bearer ${EFFECTLINT_MISSING_TOKEN}"},
            },
        },
    )
    with pytest.raises(ValueError, match="is unset"):
        load_manifest(manifest)


def test_stdio_default_excludes_keep_node_runtime_dependencies(tmp_path: Path) -> None:
    manifest = write(
        tmp_path / "effectlint.json",
        {
            "server": "node",
            "transport": {"type": "stdio", "command": ["node", "server.mjs"]},
            "probes": {},
        },
    )
    spec = load_manifest(manifest)
    assert "node_modules" not in spec.settings.exclude_patterns
    assert "dist" not in spec.settings.exclude_patterns
