# EffectLint

[![CI](https://github.com/chagdhar/effectlint/actions/workflows/ci.yml/badge.svg)](https://github.com/chagdhar/effectlint/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**EffectLint is a pre-merge CI gate for teams shipping MCP servers.** It executes configured tool calls against disposable test fixtures and fails when observed behavior contradicts `readOnlyHint`, `destructiveHint`, `idempotentHint`, or `openWorldHint`.

MCP annotations are useful risk hints, but they are supplied by the server and are not behavioral guarantees. EffectLint turns those declarations into executable regression tests with text, JSON, and SARIF evidence.

> **Release status:** v0.2.0 is a public alpha. Local stdio servers run from a temporary project copy in a subprocess. That runner is safer than executing against the original fixture, but it is not a container, VM, seccomp profile, or kernel security boundary.

## Who it is for

EffectLint is designed for:

- MCP server maintainers who want annotation checks on every pull request;
- platform teams reviewing internal MCP servers before enabling them;
- registries and marketplaces that need reproducible behavioral evidence;
- security engineers who want deterministic checks alongside broader MCP threat scanners.

The initial buyer wedge is **the engineering team shipping an MCP server**, with the CLI installed in CI before a release or registry submission.

## What it detects

| Declaration | EffectLint check |
|---|---|
| `readOnlyHint: true` | Fails when observed files or SQLite state change |
| `destructiveHint: false` | Fails when observed files, tables, or rows are removed |
| `idempotentHint: true` | Repeats the same call and fails when observed persistent state changes again |
| `openWorldHint: false` | Fails on outbound TCP attempts when Python network instrumentation is enabled |

The bundled fixture intentionally violates all four declarations:

```text
[FAIL] get_customer_profile  → SQLite write despite readOnlyHint=true
[FAIL] archive_report        → file deletion despite destructiveHint=false
[FAIL] create_refund         → duplicate row despite idempotentHint=true
[FAIL] summarize_ticket      → outbound TCP attempt despite openWorldHint=false
```

## Supported transports

| Transport | Tool discovery/calls | Files and SQLite | Network observation |
|---|---:|---:|---:|
| Python stdio | Yes | Yes | Yes, Python socket instrumentation |
| Node/TypeScript, Go, or other stdio command | Yes | Yes | Not yet |
| Streamable HTTP with local workspace | Yes | Yes | Not yet |
| Remote Streamable HTTP | Yes, explicit opt-in | Only when a local observable workspace is configured | Not yet |

For HTTP servers without a local observable workspace, EffectLint reports that state-dependent annotations were not verified instead of claiming a pass.

## Requirements

- Python 3.11–3.14
- deterministic test inputs and disposable accounts or fixtures
- the runtime required by the server command, such as Node.js for a Node MCP server

## Install from source

Bash or Zsh:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Fish:

```fish
python -m venv .venv
source .venv/bin/activate.fish
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Run the bundled fixture

```bash
effectlint demo
```

The demo returns exit code `0` because findings are expected. Use strict mode to exercise CI behavior:

```bash
effectlint demo --strict
```

## Configure a Python stdio server

```bash
effectlint init \
  --python-script server.py \
  --workspace workspace \
  --name my-python-mcp-server
```

## Configure a Node or other stdio server

```bash
effectlint init \
  --stdio-command "node dist/server.js" \
  --workspace test-fixture \
  --name my-node-mcp-server
```

EffectLint runs generic stdio commands without a shell. The command executes from a temporary copy of the manifest directory.

## Configure Streamable HTTP

Local server:

```bash
effectlint init \
  --url http://127.0.0.1:3000/mcp \
  --workspace test-fixture \
  --name my-http-mcp-server
```

Authenticated endpoint using an explicit environment variable:

```bash
effectlint init \
  --url https://staging.example.com/mcp \
  --header 'Authorization=Bearer ${MCP_TEST_TOKEN}' \
  --allow-remote \
  --name staging-mcp-server
```

Remote invocation is disabled by default. Enable it only for a test server you are authorized to call. Never use production credentials or irreversible probe inputs.

## Validate configuration

```bash
effectlint validate effectlint.json
```

The repository includes [`schemas/effectlint.schema.json`](schemas/effectlint.schema.json) for editor completion and static validation.

## Inspect declarations

```bash
effectlint inspect effectlint.json
```

## Scan

```bash
effectlint scan effectlint.json
```

Scan one tool:

```bash
effectlint scan effectlint.json --tool create_refund
```

Write JSON or SARIF:

```bash
effectlint scan effectlint.json --format json --output reports/effectlint.json
effectlint scan effectlint.json --format sarif --output reports/effectlint.sarif
```

Control CI failure behavior:

```bash
effectlint scan effectlint.json --fail-on error
effectlint scan effectlint.json --fail-on warning
effectlint scan effectlint.json --fail-on never
```

Exit codes:

- `0`: scan passed, or `--fail-on never`
- `1`: findings met the configured failure threshold
- `2`: configuration, discovery, or scanner-level failure

## Configuration

```json
{
  "schemaVersion": 1,
  "server": {
    "name": "my-mcp-server",
    "protocolVersion": "2025-11-25"
  },
  "transport": {
    "type": "stdio",
    "command": ["node", "dist/server.js"],
    "instrumentation": "none",
    "env": {}
  },
  "workspace": "test-fixture",
  "scan": {
    "networkMode": "off",
    "timeoutSeconds": 5,
    "inheritEnvironment": false,
    "allowRemote": false
  },
  "probes": {
    "create_refund": {
      "input": {"payment_id": "pay_123", "amount": 5000},
      "ignoreFindings": []
    }
  }
}
```

See [Manifest reference](docs/manifest.md) for all fields.

## GitHub Actions

```yaml
- name: Install EffectLint
  run: python -m pip install .

- name: Verify MCP annotations
  run: effectlint scan effectlint.json --format sarif --output effectlint.sarif

- uses: github/codeql-action/upload-sarif@v3
  if: always()
  with:
    sarif_file: effectlint.sarif
```

See [CI integration](docs/ci.md).

## Positioning

EffectLint is not intended to replace broad MCP security scanners:

- [Snyk Agent Scan](https://github.com/snyk/agent-scan) inventories agent components and scans for threats such as prompt injection, malicious content, and sensitive-data handling.
- [Cisco AI Defense MCP Scanner](https://github.com/cisco-ai-defense/mcp-scanner) combines multiple security scanning engines.
- [Sunpeak](https://sunpeak.ai/blogs/testing-mcp-tool-annotations/) publishes tooling and guidance for testing MCP annotations in CI.

EffectLint's narrow wedge is **black-box, protocol-driven regression testing of declared tool effects**, with reproducible local state evidence and CI-native output. The public-alpha goal is not to claim that no adjacent products exist; it is to make behavioral annotation checks deterministic, inspectable, and easy to add to a pull request.

## Product direction

The open-source CLI is the adoption layer. A future hosted product can add organization-wide baselines, historical drift, registry certification, policy packs, review workflows, and managed hardened runners. Those hosted capabilities are not part of v0.2.0.

## Development

```bash
scripts/dev-check.sh
```

The check runs formatting, linting, strict type checking, tests with measured coverage, package builds, metadata checks, wheel installation, and bundled behavior scans.

## Security model

Run EffectLint only against disposable development fixtures and test accounts. Read [Security model](docs/security-model.md) before executing third-party code.

## Current limitations

- The subprocess runner is not a hardened malware-analysis sandbox.
- Large dependency trees such as `node_modules` are copied unless explicitly excluded.
- Python network instrumentation can be bypassed by native extensions or child processes.
- Generic Node/Go stdio and HTTP transports do not yet have network observation.
- Filesystem observation is limited to the configured workspace.
- Database semantic inspection supports SQLite.
- Generated inputs cannot infer valid business-domain values.
- Remote HTTP scans cannot observe remote persistent state unless a local test workspace mirrors it.

## License

Apache License 2.0. See [LICENSE](LICENSE).
