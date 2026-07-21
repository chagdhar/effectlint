from __future__ import annotations

import argparse
import json
import shlex
import sys
from importlib.resources import as_file, files
from pathlib import Path
from typing import Any

from . import __version__
from .generator import example_from_schema
from .manifest import load_manifest, write_manifest
from .mcp_sandbox import discover_tools
from .reporting import render_discovery_text, render_json, render_sarif, render_text
from .scanner import scan_manifest


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "version":
            print(__version__)
            return 0
        if args.command == "demo":
            resource = files("effectlint").joinpath("demo_assets/effectlint.json")
            with as_file(resource) as manifest:
                report = scan_manifest(manifest)
            render_text(report, sys.stdout)
            return 1 if args.strict and not report.passed else 0
        if args.command == "scan":
            selected = set(args.tool) if args.tool else None
            report = scan_manifest(args.manifest, selected_tools=selected)
            with _output_stream(args.output) as stream:
                _render_report(report, args.format, stream)
            return _scan_exit_code(report, args.fail_on)
        if args.command == "validate":
            spec = load_manifest(Path(args.manifest))
            print(f"Valid EffectLint manifest for {spec.name}: {spec.manifest}")
            return 0
        if args.command == "inspect":
            spec = load_manifest(Path(args.manifest))
            tools = [tool.to_dict() for tool in discover_tools(spec)]
            if args.format == "json":
                json.dump({"server": spec.name, "tools": tools}, sys.stdout, indent=2)
                sys.stdout.write("\n")
            else:
                render_discovery_text(spec.name, tools, sys.stdout)
            return 0
        if args.command == "init":
            return _init_manifest(args)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"effectlint: error: {exc}", file=sys.stderr)
        return 2

    parser.error("missing command")


def _init_manifest(args: argparse.Namespace) -> int:
    output = Path(args.output).resolve()
    project_root = output.parent
    workspace_relative = _relative_workspace(args.workspace, project_root)
    transport = _init_transport(args, project_root)
    payload: dict[str, Any] = {
        "$schema": (
            "https://raw.githubusercontent.com/chagdhar/effectlint/main/"
            "schemas/effectlint.schema.json"
        ),
        "schemaVersion": 1,
        "server": {"name": args.name, "protocolVersion": args.protocol_version},
        "transport": transport,
        "scan": {
            "networkMode": "block-external",
            "allowRemote": bool(args.allow_remote),
        },
        "probes": {},
    }
    if workspace_relative is not None:
        payload["workspace"] = workspace_relative

    write_manifest(output, payload, force=args.force)
    try:
        spec = load_manifest(output)
        tools = discover_tools(spec)
        payload["probes"] = {
            tool.name: {"input": example_from_schema(tool.input_schema)} for tool in tools
        }
        write_manifest(output, payload, force=True)
    except Exception:
        output.unlink(missing_ok=True)
        raise
    print(f"Created {output} with {len(payload['probes'])} generated probes.")
    return 0


def _relative_workspace(value: str | None, project_root: Path) -> str | None:
    if value is None:
        return None
    workspace = Path(value).resolve()
    try:
        return workspace.relative_to(project_root).as_posix()
    except ValueError as exc:
        raise ValueError("--workspace must be inside the output directory") from exc


def _init_transport(args: argparse.Namespace, project_root: Path) -> dict[str, Any]:
    if args.python_script:
        script = Path(args.python_script).resolve()
        try:
            script_relative = script.relative_to(project_root).as_posix()
        except ValueError as exc:
            raise ValueError("--python-script must be inside the output directory") from exc
        return {
            "type": "stdio",
            "command": ["{python}", script_relative],
            "instrumentation": "python",
        }
    if args.stdio_command:
        command = shlex.split(args.stdio_command)
        if not command:
            raise ValueError("--stdio-command must contain an executable")
        return {
            "type": "stdio",
            "command": command,
            "instrumentation": args.instrumentation,
        }
    if args.url:
        headers = _parse_headers(args.header)
        return {"type": "streamable-http", "url": args.url, "headers": headers}
    raise ValueError("Choose --python-script, --stdio-command, or --url")


def _parse_headers(values: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for item in values:
        name, separator, value = item.partition("=")
        if not separator or not name.strip():
            raise ValueError("--header must use NAME=VALUE")
        headers[name.strip()] = value
    return headers


def _render_report(report: Any, format_name: str, stream: Any) -> None:
    if format_name == "json":
        render_json(report, stream)
    elif format_name == "sarif":
        render_sarif(report, stream)
    else:
        render_text(report, stream)


def _scan_exit_code(report: Any, fail_on: str) -> int:
    if fail_on == "never":
        return 0
    return 1 if report.has_findings_at(fail_on) else 0


class _output_stream:
    def __init__(self, path: str | None) -> None:
        self.path = path
        self.stream: Any = None

    def __enter__(self) -> Any:
        if self.path:
            destination = Path(self.path)
            destination.parent.mkdir(parents=True, exist_ok=True)
            self.stream = destination.open("w", encoding="utf-8")
        else:
            self.stream = sys.stdout
        return self.stream

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self.path and self.stream is not None:
            self.stream.close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="effectlint",
        description="Verify MCP tool annotations against observed behavior.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    scan = subparsers.add_parser("scan", help="run configured behavioral probes")
    scan.add_argument("manifest", help="path to effectlint.json")
    scan.add_argument("--format", choices=("text", "json", "sarif"), default="text")
    scan.add_argument("--output", help="write the report to a file")
    scan.add_argument(
        "--fail-on",
        choices=("error", "warning", "never"),
        default="error",
        help="minimum finding severity that returns exit code 1",
    )
    scan.add_argument("--tool", action="append", help="scan only the named tool; repeatable")

    validate = subparsers.add_parser(
        "validate", help="validate a manifest without starting a server"
    )
    validate.add_argument("manifest", help="path to effectlint.json")

    inspect = subparsers.add_parser("inspect", help="list tools and declared annotations")
    inspect.add_argument("manifest", help="path to effectlint.json")
    inspect.add_argument("--format", choices=("text", "json"), default="text")

    init = subparsers.add_parser("init", help="generate a manifest and starter probes")
    source = init.add_mutually_exclusive_group(required=True)
    source.add_argument("--python-script", help="local Python MCP server script")
    source.add_argument(
        "--stdio-command",
        help='local stdio command, for example "node dist/server.js"',
    )
    source.add_argument("--url", help="Streamable HTTP MCP endpoint")
    init.add_argument(
        "--workspace",
        help="local directory whose files and SQLite state are observed",
    )
    init.add_argument(
        "--instrumentation",
        choices=("none", "python"),
        default="none",
        help="network instrumentation for stdio commands",
    )
    init.add_argument(
        "--header",
        action="append",
        default=[],
        help="HTTP header NAME=VALUE; supports ${ENV_VAR}; repeatable",
    )
    init.add_argument(
        "--allow-remote",
        action="store_true",
        help="allow non-loopback HTTP endpoints",
    )
    init.add_argument("--name", default="my-mcp-server", help="server name")
    init.add_argument("--protocol-version", default="2025-11-25")
    init.add_argument("--output", default="effectlint.json")
    init.add_argument("--force", action="store_true")

    demo = subparsers.add_parser("demo", help="run the bundled intentionally unsafe fixture")
    demo.add_argument(
        "--strict",
        action="store_true",
        help="return exit code 1 for the expected findings",
    )
    subparsers.add_parser("version", help="print the installed version")
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
