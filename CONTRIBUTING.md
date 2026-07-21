# Contributing

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
scripts/dev-check.sh
```

Fish users should activate with `source .venv/bin/activate.fish`.

## Pull requests

- Add tests for behavior changes.
- Keep probe fixtures deterministic and offline.
- Do not weaken security warnings or imply the subprocess runner is a hardened sandbox.
- Update `CHANGELOG.md` for user-visible changes.
- Run `scripts/dev-check.sh` before submitting.

## Commit style

Use concise conventional-style subjects, for example:

```text
feat: add SARIF report output
fix: terminate timed-out server process groups
docs: clarify network observer limitations
```
