#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
rm -rf build dist .coverage coverage.xml

python -m json.tool schemas/effectlint.schema.json >/dev/null
python -m compileall -q effectlint examples tests
python -m ruff format --check .
python -m ruff check .
python -m mypy effectlint
python -m pytest --cov=effectlint --cov-report=term-missing --cov-report=xml
python -m build
python -m twine check dist/*
python -m pip check

if command -v node >/dev/null 2>&1; then
  node_output="$(mktemp)"
  effectlint scan examples/node_server/effectlint.json --fail-on never | tee "$node_output"
  grep -q 'READ_ONLY_VIOLATION' "$node_output"
  rm -f "$node_output"
fi

wheel="$(find dist -maxdepth 1 -name 'effectlint-*.whl' -print -quit)"
test_env="$(mktemp -d)"
trap 'rm -rf "$test_env"' EXIT
python -m venv "$test_env/venv"
"$test_env/venv/bin/python" -m pip install --quiet "$wheel"
"$test_env/venv/bin/effectlint" --version
"$test_env/venv/bin/effectlint" demo | tee "$test_env/demo.txt"
grep -q 'Result: FAIL — 4/4 tools failed, 4 active findings' "$test_env/demo.txt"

printf '\nEffectLint development checks passed.\n'
