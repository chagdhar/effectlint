from __future__ import annotations

import argparse
import sys
from importlib.resources import files
from pathlib import Path

from . import __version__
from .reporting import render_json, render_text
from .scanner import scan_manifest


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        print(__version__)
        return 0

    if args.command == "demo":
        manifest = Path(str(files("effectlint").joinpath("demo_assets/effectlint.json")))
        report = scan_manifest(manifest)
        render_text(report, sys.stdout)
        return 0

    if args.command == "scan":
        try:
            report = scan_manifest(args.manifest)
        except (ValueError, RuntimeError) as exc:
            print(f"effectlint: error: {exc}", file=sys.stderr)
            return 2
        stream = sys.stdout
        should_close = False
        if args.output:
            stream = open(args.output, "w", encoding="utf-8")
            should_close = True
        try:
            if args.format == "json":
                render_json(report, stream)
            else:
                render_text(report, stream)
        finally:
            if should_close:
                stream.close()
        if report.passed or args.no_fail:
            return 0
        return 1

    parser.error("missing command")
    return 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="effectlint",
        description="Verify MCP-style tool annotations against observed behavior.",
    )
    subparsers = parser.add_subparsers(dest="command")

    scan = subparsers.add_parser("scan", help="scan a JSON tool manifest")
    scan.add_argument("manifest", help="path to effectlint.json")
    scan.add_argument("--format", choices=("text", "json"), default="text")
    scan.add_argument("--output", help="write report to a file")
    scan.add_argument("--no-fail", action="store_true", help="return exit code 0 even when mismatches are found")

    subparsers.add_parser("demo", help="run the included intentionally unsafe demo tools")
    subparsers.add_parser("version", help="print the installed version")
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
