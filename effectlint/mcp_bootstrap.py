from __future__ import annotations

import argparse
import runpy
from pathlib import Path

from .network import install_network_observer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", required=True)
    args = parser.parse_args(argv)
    install_network_observer()
    runpy.run_path(str(Path(args.script).resolve()), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
