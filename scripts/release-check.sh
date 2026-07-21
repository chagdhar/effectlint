#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ -n "$(git status --porcelain)" ]]; then
  echo "release-check: working tree is not clean" >&2
  exit 1
fi

python - <<'PY'
import re
from pathlib import Path

pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
init = Path("effectlint/__init__.py").read_text(encoding="utf-8")
project_version = re.search(r'^version = "([^"]+)"$', pyproject, re.MULTILINE).group(1)
package_version = re.search(r'^__version__ = "([^"]+)"$', init, re.MULTILINE).group(1)
if project_version != package_version:
    raise SystemExit(f"version mismatch: pyproject={project_version}, package={package_version}")
print(f"release version: {project_version}")
PY

scripts/dev-check.sh
