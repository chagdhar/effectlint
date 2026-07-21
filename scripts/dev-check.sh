#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
python -m compileall -q effectlint examples tests
pytest
effectlint demo | tee /tmp/effectlint-demo-output.txt
grep -q 'Result: FAIL — 4/4 tools failed, 4 findings' /tmp/effectlint-demo-output.txt
printf '\nEffectLint development checks passed.\n'
