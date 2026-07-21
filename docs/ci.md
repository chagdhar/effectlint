# CI integration

EffectLint is designed to run as a pre-merge behavioral gate against disposable MCP fixtures.

Exit codes:

- `0`: no finding met the configured threshold;
- `1`: a finding met `--fail-on`;
- `2`: configuration, discovery, or scanner execution failed.

## GitHub Actions

```yaml
name: EffectLint

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  security-events: write

jobs:
  effectlint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - run: python -m pip install effectlint
      - name: Verify MCP annotations
        run: effectlint scan effectlint.json --format sarif --output effectlint.sarif
      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: effectlint.sarif
```

Until the package is published, replace the install line with:

```yaml
- run: python -m pip install .
```

## Node MCP servers

Install the runtime and project dependencies before running EffectLint:

```yaml
- uses: actions/setup-node@v4
  with:
    node-version: "22"
    cache: npm
- run: npm ci
- run: npm run build
- run: python -m pip install effectlint
- run: effectlint scan effectlint.json
```

## Baselines and suppressions

Prefer fixing an annotation or implementation over suppressing a finding. When a finding is intentional, add its rule code under the tool's `ignoreFindings` list and document the reason in code review.

## Safety

CI must use a disposable workspace and test credentials. Do not inject production secrets into a server under behavioral testing. Remote HTTP scanning should target a dedicated staging fixture, never a production endpoint.
