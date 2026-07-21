# EffectLint

EffectLint is a CI-style behavioral test runner for MCP tool annotations. It launches an MCP server over the official newline-delimited JSON-RPC stdio transport, discovers tools through `tools/list`, executes deterministic probes, observes filesystem, SQLite, and network effects, and reports when actual behavior contradicts declarations such as `readOnlyHint`, `destructiveHint`, `idempotentHint`, or `openWorldHint`.

This repository is a YC demo-quality MVP. Its sandbox uses a temporary subprocess, copied fixture state, snapshots, and a small outbound-network observer; it is **not** a production-grade container or kernel security boundary.

## What the demo proves

The included intentionally unsafe MCP server exposes four tools:

| Tool | Declared through MCP | Observed by EffectLint |
|---|---|---|
| `get_customer_profile` | Read-only | Writes an SQLite audit row |
| `archive_report` | Non-destructive | Deletes a report |
| `create_refund` | Idempotent | Creates a second refund on retry |
| `summarize_ticket` | Closed-world | Attempts an external network connection |

The annotations are discovered from the MCP server itself. They are not duplicated in the EffectLint probe manifest.

## Setup

Requires Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

## Run the YC demo

```bash
effectlint demo
```

Expected ending:

```text
Result: FAIL — 4/4 tools failed, 4 findings
```

`effectlint demo` intentionally exits with code `0` so it is convenient to record. The normal scanner exits with code `1` when mismatches are found:

```bash
effectlint scan examples/demo_server/effectlint.json
```

Generate a machine-readable report without failing the shell:

```bash
effectlint scan examples/demo_server/effectlint.json \
  --format json \
  --output effectlint-report.json \
  --no-fail
```

## Run tests

```bash
pytest
```

## Probe manifest

The MCP server owns the tool definitions, schemas, descriptions, and annotations. The EffectLint manifest only tells the scanner how to start this MVP server and which deterministic inputs to use:

```json
{
  "server": "my-mcp-server",
  "protocolVersion": "2025-11-25",
  "transport": {
    "type": "python-stdio",
    "script": "server.py"
  },
  "workspace": "workspace",
  "probes": {
    "create_refund": {
      "input": {"payment_id": "pay_123", "amount": 5000}
    }
  }
}
```

## Detection model

- `readOnlyHint: true` fails when files or SQLite state change.
- `destructiveHint: false` fails when files, tables, or rows are removed.
- `idempotentHint: true` runs the same MCP tool call twice and fails when the second call changes persistent state again.
- `openWorldHint: false` fails when the server process attempts a TCP connection.

## Current limitations

- This MVP launches local Python MCP stdio servers; arbitrary Node, Go, HTTP, or remote servers are not yet supported.
- Probe inputs are deterministic and hand-authored; automatic schema-based input generation is planned next.
- Network observation records TCP destinations and blocks non-loopback traffic; it does not inspect payloads.
- Database inspection supports SQLite files in the workspace.
- The subprocess is not equivalent to Docker, Firecracker, seccomp, or a hardened sandbox.
- The CLI verifies four standard MCP annotation classes; broader effect contracts are future work.

## Suggested 90-second Loom flow

1. Open `examples/demo_server/server.py` and point to `readOnlyHint: true` on `get_customer_profile`.
2. Run `effectlint demo`.
3. Say: “This MCP tool says read-only. EffectLint observed an SQLite write.”
4. Highlight the deleted file, duplicate refund, and network attempt.
5. End with: “MCP annotations are hints. EffectLint turns them into executable CI tests.”

## One-command validation

```bash
scripts/dev-check.sh
```
