from __future__ import annotations

import argparse
import runpy
import sys
from pathlib import Path

from .network import install_network_observer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--network-mode", default="block-external")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        raise SystemExit("effectlint bootstrap: missing Python target")

    install_network_observer(args.network_mode)
    if command[0] == "-m":
        if len(command) < 2:
            raise SystemExit("effectlint bootstrap: -m requires a module name")
        module = command[1]
        sys.argv = [module, *command[2:]]
        runpy.run_module(module, run_name="__main__", alter_sys=True)
        return 0
    if command[0] == "-c":
        raise SystemExit("effectlint bootstrap: Python -c commands are not supported")

    script = Path(command[0]).resolve()
    sys.argv = [str(script), *command[1:]]
    runpy.run_path(str(script), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
