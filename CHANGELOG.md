# Changelog

All notable changes to EffectLint are documented here.

## [0.2.0] - 2026-07-21

### Added

- Versioned manifest schema with generic stdio commands.
- Node.js and other non-Python stdio server support for filesystem and SQLite observation.
- MCP Streamable HTTP discovery and tool calls, including JSON and SSE responses, session IDs, protocol-version headers, custom headers, and explicit remote opt-in.
- Backward compatibility for v0.1 `python-stdio` manifests.
- `effectlint init` for Python, generic stdio, and Streamable HTTP servers.
- Starter probe generation from MCP input schemas.
- `effectlint inspect` tool and annotation discovery.
- Selective tool scans and per-probe finding suppressions.
- JSON and SARIF output.
- Configurable failure thresholds.
- Environment minimization, symlink rejection, process-group cleanup, output limits, and snapshot limits.
- Per-tool scanner error reporting.
- GitHub CI, release-artifact, and optional PyPI Trusted Publishing workflows.
- Node stdio and local HTTP integration tests.
- Release, contribution, competition-positioning, and security documentation.

### Changed

- Positioned the project as a pre-merge behavioral gate for MCP server maintainers.
- Reports now distinguish verified behavior from unavailable state or network observations.
- Updated package status from demo baseline to public alpha.
- Reports include version, timing, capabilities, active findings, and remediation metadata.

### Security

- Remote HTTP invocation is disabled by default.
- HTTP headers support explicit environment-variable expansion without requiring full environment inheritance.
- Security documentation now separates stdio copying from non-isolated HTTP execution.
- Network observation language explicitly distinguishes Python instrumentation from a hardened sandbox.

## [0.1.1] - 2026-07-21

- Initial MCP stdio fixture and four behavioral checks.
- Removed fundraising-specific language from product documentation.
