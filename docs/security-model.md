# Security model

EffectLint is a behavioral regression-testing tool, not a malware sandbox.

## Stdio runner

For discovery and each stdio probe, EffectLint:

1. rejects absolute symlinks and relative symlinks that escape the project;
2. preserves validated internal relative symlinks while copying the project into a temporary directory;
3. replaces `HOME` with a temporary directory;
4. uses a reduced inherited environment by default;
5. observes only the configured workspace;
6. starts the MCP server in a separate process group;
7. enforces response, stderr, snapshot, and execution limits;
8. terminates the process group after the probe;
9. deletes the copied fixture.

This does not prevent the process from reading or modifying other host paths it can access. Run untrusted code inside a disposable VM or hardened container.

## Streamable HTTP runner

For HTTP transports, EffectLint connects to an already running server. It does not copy or isolate that server.

- Loopback endpoints are allowed by default.
- Non-loopback endpoints require `scan.allowRemote: true`.
- The configured local workspace is observed when present.
- Without a local workspace, state-dependent annotations are reported as unverified.
- EffectLint cannot undo remote side effects.

Only use test servers, test accounts, and reversible probe inputs.

## Python network instrumentation

When `transport.instrumentation` is `python`, EffectLint wraps `socket.create_connection` and `socket.socket.connect`. It records destinations and, in `block-external` mode, blocks non-loopback connections.

This does **not** cover:

- native extensions that bypass Python's socket functions;
- DNS queries made outside those functions;
- child processes;
- direct syscalls;
- non-Python MCP servers;
- filesystem access outside the configured workspace;
- CPU, memory, process, or fork exhaustion.

## Secret handling

- Stdio processes receive a reduced environment unless `inheritEnvironment` is enabled.
- HTTP header values can reference explicit `${ENV_VAR}` placeholders.
- Reports can contain tool inputs, outputs, filenames, destinations, and error messages. Treat reports as potentially sensitive.
- EffectLint does not currently redact report fields automatically.

## Safe usage

- Use deterministic fixtures and test tenants.
- Review generated probes before execution.
- Never use production credentials.
- Do not test irreversible tools against production systems.
- Keep `inheritEnvironment` disabled unless required.
- Keep remote HTTP disabled unless explicitly needed.
- Run third-party servers in a VM or hardened container owned by you.

## Reporting vulnerabilities

Follow [SECURITY.md](../SECURITY.md). Do not open a public issue containing an unpatched vulnerability, exploit payload, secret, or private customer data.
