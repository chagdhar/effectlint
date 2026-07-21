# Manifest reference

EffectLint reads `effectlint.json` from the MCP server project. The current schema version is `1`. The repository includes [`schemas/effectlint.schema.json`](../schemas/effectlint.schema.json) for editor completion.

## Top-level fields

### `server`

```json
{
  "name": "billing-mcp",
  "protocolVersion": "2025-11-25"
}
```

`protocolVersion` is requested during MCP initialization. The server can negotiate a supported version in its initialize response.

## Stdio transport

```json
{
  "transport": {
    "type": "stdio",
    "command": ["node", "dist/server.js"],
    "instrumentation": "none",
    "env": {"APP_MODE": "effectlint"}
  }
}
```

The command is executed directly without a shell from a temporary copy of the manifest directory. This supports Python, Node.js, TypeScript launchers, Go binaries, and other stdio MCP servers.

Supported substitutions:

- `{python}`: the interpreter running EffectLint;
- `{manifestDir}`: the temporary copied project directory;
- `{workspace}`: the temporary observed workspace.

`instrumentation` values:

- `python`: starts a Python target through EffectLint's socket observer;
- `none`: executes the command directly. Filesystem and SQLite checks remain available, while network checks are reported as unavailable.

Python instrumentation supports scripts and `python -m module` targets. It is not a kernel security boundary.

## Streamable HTTP transport

```json
{
  "transport": {
    "type": "streamable-http",
    "url": "http://127.0.0.1:3000/mcp",
    "headers": {
      "Authorization": "Bearer ${MCP_TEST_TOKEN}"
    }
  }
}
```

EffectLint supports JSON and Server-Sent Event responses for the MCP Streamable HTTP request path, session IDs, and negotiated protocol-version headers.

Header values can reference explicitly named environment variables using `${NAME}`. EffectLint fails configuration loading when a referenced variable is unset. Do not commit literal secrets.

Non-loopback URLs are rejected unless `scan.allowRemote` is `true`. This opt-in exists because tool probes can create real external side effects.

## `workspace`

```json
{"workspace": "test-fixture"}
```

The workspace is the directory whose files and SQLite databases are compared before and after a tool call. It must resolve inside the manifest directory.

- Stdio transports require a workspace. When omitted, `workspace` is used.
- HTTP transports can omit it, but state-dependent annotations will be reported as unverified.
- For a locally running HTTP server, configure a workspace that the server actually mutates.

## `scan`

```json
{
  "scan": {
    "timeoutSeconds": 5,
    "maxFileBytes": 10485760,
    "maxDatabaseRows": 10000,
    "maxOutputBytes": 1000000,
    "networkMode": "block-external",
    "inheritEnvironment": false,
    "allowRemote": false,
    "exclude": [
      ".git",
      ".venv",
      "__pycache__"
    ]
  }
}
```

`networkMode` applies to Python stdio instrumentation:

- `block-external`: record attempts and reject non-loopback TCP connections;
- `observe`: record and allow TCP connections; use only in an isolated test environment;
- `off`: do not install the Python observer.

`inheritEnvironment` defaults to `false`. EffectLint carries a small operating-system allowlist into stdio processes and then applies `transport.env`.

`allowRemote` defaults to `false`. Set it only for a disposable remote test server you are authorized to invoke.

## `probes`

```json
{
  "probes": {
    "tool_name": {
      "input": {"id": "fixture_123"},
      "timeoutSeconds": 10,
      "enabled": true,
      "ignoreFindings": ["UNDECLARED_MUTATION"]
    }
  }
}
```

Inputs must be deterministic and safe to repeat. EffectLint repeats calls marked `idempotentHint: true`.

`ignoreFindings` suppresses matching rule codes for that tool while preserving them in the raw result object. Suppressions should include a review comment in the repository that explains why they are acceptable.

## Generated probes

`effectlint init` discovers tools and generates starter inputs from common JSON Schema shapes. Generated values are placeholders, not valid business data. Review every probe before scanning.

Python stdio:

```bash
effectlint init --python-script server.py --workspace workspace
```

Generic stdio:

```bash
effectlint init --stdio-command "node dist/server.js" --workspace test-fixture
```

Streamable HTTP:

```bash
effectlint init --url http://127.0.0.1:3000/mcp --workspace test-fixture
```

## Legacy compatibility

The v0.1 manifest remains accepted:

```json
{
  "server": "legacy-server",
  "transport": {"type": "python-stdio", "script": "server.py"},
  "workspace": "workspace",
  "probes": {"tool": {"input": {}}}
}
```

It is converted internally to a stdio command with Python instrumentation.
