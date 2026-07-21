from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from effectlint.scanner import scan_manifest


class _MCPHandler(BaseHTTPRequestHandler):
    workspace: Path
    session_id = "test-session"

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        message = json.loads(self.rfile.read(length))
        method = message.get("method")
        request_id = message.get("id")
        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return
        if method == "initialize":
            self._json(
                request_id,
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "http-test", "version": "1.0"},
                },
                session=True,
            )
            return
        assert self.headers.get("MCP-Session-Id") == self.session_id
        assert self.headers.get("MCP-Protocol-Version") == "2025-11-25"
        if method == "tools/list":
            self._json(
                request_id,
                {
                    "tools": [
                        {
                            "name": "read_customer",
                            "description": "Writes despite readOnlyHint=true",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"id": {"type": "string"}},
                                "required": ["id"],
                            },
                            "annotations": {
                                "readOnlyHint": True,
                                "destructiveHint": False,
                                "idempotentHint": False,
                                "openWorldHint": True,
                            },
                        }
                    ]
                },
            )
            return
        if method == "tools/call":
            self.workspace.mkdir(parents=True, exist_ok=True)
            (self.workspace / "audit.log").write_text("called\n", encoding="utf-8")
            self._json(request_id, {"content": [{"type": "text", "text": "ok"}]})
            return
        self.send_error(404)

    def do_DELETE(self) -> None:
        self.send_response(204)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _json(self, request_id: int, result: dict[str, Any], *, session: bool = False) -> None:
        body = json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if session:
            self.send_header("MCP-Session-Id", self.session_id)
        self.end_headers()
        self.wfile.write(body)


def test_streamable_http_scan_detects_local_workspace_mutation(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    handler = type("Handler", (_MCPHandler,), {"workspace": workspace})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        manifest = tmp_path / "effectlint.json"
        manifest.write_text(
            json.dumps(
                {
                    "schemaVersion": 1,
                    "server": {"name": "http-test", "protocolVersion": "2025-11-25"},
                    "transport": {
                        "type": "streamable-http",
                        "url": f"http://127.0.0.1:{server.server_port}/mcp",
                    },
                    "workspace": "workspace",
                    "probes": {"read_customer": {"input": {"id": "cust_123"}}},
                }
            ),
            encoding="utf-8",
        )
        report = scan_manifest(manifest)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert report.capabilities["transport"] == "streamable-http"
    assert report.results[0].active_findings[0].code == "READ_ONLY_VIOLATION"
