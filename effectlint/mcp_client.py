from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, TextIO


class MCPClientError(RuntimeError):
    pass


class StdioMCPClient:
    def __init__(
        self,
        script: Path,
        workspace: Path,
        network_log: Path,
        protocol_version: str,
        timeout_seconds: float,
    ) -> None:
        environment = os.environ.copy()
        environment["EFFECTLINT_WORKSPACE"] = str(workspace)
        environment["EFFECTLINT_NETWORK_LOG"] = str(network_log)
        self._process = subprocess.Popen(
            [sys.executable, "-m", "effectlint.mcp_bootstrap", "--script", str(script)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=environment,
        )
        assert self._process.stdin is not None
        assert self._process.stdout is not None
        assert self._process.stderr is not None
        self._stdin = self._process.stdin
        self._stdout_queue: queue.Queue[str | None] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._start_reader(self._process.stdout, self._stdout_queue)
        self._start_stderr_reader(self._process.stderr)
        self._next_id = 1
        self._timeout = timeout_seconds
        self.protocol_version = protocol_version

    def initialize(self) -> dict[str, Any]:
        result = self.request(
            "initialize",
            {
                "protocolVersion": self.protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "effectlint", "version": "0.1.0"},
            },
        )
        self.notify("notifications/initialized", {})
        return result

    def list_tools(self) -> list[dict[str, Any]]:
        result = self.request("tools/list", {})
        tools = result.get("tools")
        if not isinstance(tools, list):
            raise MCPClientError("tools/list response did not contain a tools array")
        return [tool for tool in tools if isinstance(tool, dict)]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + self._timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise MCPClientError(f"Timed out waiting for MCP response to {method}")
            try:
                line = self._stdout_queue.get(timeout=remaining)
            except queue.Empty as exc:
                raise MCPClientError(f"Timed out waiting for MCP response to {method}") from exc
            if line is None:
                raise MCPClientError(
                    f"MCP server exited while waiting for {method}. stderr: {self.stderr.strip()}"
                )
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                raise MCPClientError(f"MCP server wrote invalid JSON to stdout: {line!r}") from exc
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise MCPClientError(f"MCP error for {method}: {message['error']}")
            result = message.get("result", {})
            if not isinstance(result, dict):
                raise MCPClientError(f"MCP result for {method} must be an object")
            return result

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    @property
    def stderr(self) -> str:
        return "".join(self._stderr_lines)

    def close(self) -> None:
        if self._process.poll() is not None:
            return
        try:
            self._stdin.close()
        except OSError:
            pass
        try:
            self._process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self._process.terminate()
            try:
                self._process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=1)

    def __enter__(self) -> "StdioMCPClient":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def _send(self, message: dict[str, Any]) -> None:
        if self._process.poll() is not None:
            raise MCPClientError(f"MCP server is not running. stderr: {self.stderr.strip()}")
        self._stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        self._stdin.flush()

    @staticmethod
    def _start_reader(stream: TextIO, target: queue.Queue[str | None]) -> None:
        def run() -> None:
            try:
                for line in stream:
                    target.put(line.rstrip("\n"))
            finally:
                target.put(None)

        threading.Thread(target=run, daemon=True).start()

    def _start_stderr_reader(self, stream: TextIO) -> None:
        def run() -> None:
            for line in stream:
                self._stderr_lines.append(line)

        threading.Thread(target=run, daemon=True).start()
