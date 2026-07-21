from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import threading
import time
from contextlib import suppress
from pathlib import Path
from typing import Any, Protocol, TextIO, cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import __version__


class MCPClientError(RuntimeError):
    pass


class MCPClient(Protocol):
    protocol_version: str

    def initialize(self) -> dict[str, Any]: ...

    def list_tools(self) -> list[dict[str, Any]]: ...

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...

    @property
    def stderr(self) -> str: ...

    @property
    def stderr_truncated(self) -> bool: ...

    def close(self) -> None: ...

    def __enter__(self) -> MCPClient: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None: ...


class _ProtocolMixin:
    protocol_version: str

    def initialize(self) -> dict[str, Any]:
        result = self.request(
            "initialize",
            {
                "protocolVersion": self.protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "effectlint", "version": __version__},
            },
        )
        negotiated = result.get("protocolVersion")
        if isinstance(negotiated, str):
            self.protocol_version = negotiated
        self.notify("notifications/initialized", {})
        return result

    def list_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            result = self.request("tools/list", params)
            page = result.get("tools")
            if not isinstance(page, list):
                raise MCPClientError("tools/list response did not contain a tools array")
            tools.extend(tool for tool in page if isinstance(tool, dict))
            next_cursor = result.get("nextCursor")
            if not isinstance(next_cursor, str) or not next_cursor:
                return tools
            cursor = next_cursor

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def notify(self, method: str, params: dict[str, Any]) -> None:
        raise NotImplementedError


class StdioMCPClient(_ProtocolMixin):
    def __init__(
        self,
        command: tuple[str, ...],
        cwd: Path,
        environment: dict[str, str],
        protocol_version: str,
        timeout_seconds: float,
        max_output_bytes: int,
    ) -> None:
        popen_kwargs: dict[str, Any] = {}
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        self._process = subprocess.Popen(
            list(command),
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=environment,
            **popen_kwargs,
        )
        assert self._process.stdin is not None
        assert self._process.stdout is not None
        assert self._process.stderr is not None
        self._stdin = self._process.stdin
        self._stdout_queue: queue.Queue[str | None] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._stderr_bytes = 0
        self._stderr_truncated = False
        self._max_output_bytes = max_output_bytes
        self._start_reader(cast(TextIO, self._process.stdout), self._stdout_queue)
        self._start_stderr_reader(cast(TextIO, self._process.stderr))
        self._next_id = 1
        self._timeout = timeout_seconds
        self.protocol_version = protocol_version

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
            if len(line.encode("utf-8", errors="replace")) > self._max_output_bytes:
                raise MCPClientError("MCP server response exceeded scan.maxOutputBytes")
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                raise MCPClientError(f"MCP server wrote invalid JSON to stdout: {line!r}") from exc
            if not isinstance(message, dict) or message.get("id") != request_id:
                continue
            return _extract_result(method, message)

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    @property
    def stderr(self) -> str:
        return "".join(self._stderr_lines)

    @property
    def stderr_truncated(self) -> bool:
        return self._stderr_truncated

    def close(self) -> None:
        if self._process.poll() is not None:
            return
        with suppress(OSError):
            self._stdin.close()
        try:
            self._process.wait(timeout=0.1)
            return
        except subprocess.TimeoutExpired:
            pass

        if os.name == "posix":
            with suppress(ProcessLookupError):
                os.killpg(self._process.pid, signal.SIGTERM)
        else:
            self._process.terminate()
        try:
            self._process.wait(timeout=0.25)
            return
        except subprocess.TimeoutExpired:
            pass
        if os.name == "posix":
            with suppress(ProcessLookupError):
                os.killpg(self._process.pid, signal.SIGKILL)
        else:
            self._process.kill()
        with suppress(subprocess.TimeoutExpired):
            self._process.wait(timeout=0.25)

    def __enter__(self) -> StdioMCPClient:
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
                encoded = line.encode("utf-8", errors="replace")
                remaining = self._max_output_bytes - self._stderr_bytes
                if remaining <= 0:
                    self._stderr_truncated = True
                    continue
                if len(encoded) > remaining:
                    self._stderr_lines.append(encoded[:remaining].decode("utf-8", errors="replace"))
                    self._stderr_bytes += remaining
                    self._stderr_truncated = True
                    continue
                self._stderr_lines.append(line)
                self._stderr_bytes += len(encoded)

        threading.Thread(target=run, daemon=True).start()


class StreamableHttpMCPClient(_ProtocolMixin):
    def __init__(
        self,
        url: str,
        headers: dict[str, str],
        protocol_version: str,
        timeout_seconds: float,
        max_output_bytes: int,
    ) -> None:
        self._url = url
        self._headers = dict(headers)
        self._timeout = timeout_seconds
        self._max_output_bytes = max_output_bytes
        self._next_id = 1
        self._session_id: str | None = None
        self.protocol_version = protocol_version

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        message = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        payload, response_headers = self._post(
            message,
            method=method,
            name=_request_name(params),
            request_id=request_id,
        )
        session_id = response_headers.get("mcp-session-id")
        if session_id:
            self._session_id = session_id
        response = _parse_http_message(payload, request_id, self._max_output_bytes)
        return _extract_result(method, response)

    def notify(self, method: str, params: dict[str, Any]) -> None:
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        self._post(
            message,
            method=method,
            name=_request_name(params),
            request_id=None,
            allow_empty=True,
        )

    @property
    def stderr(self) -> str:
        return ""

    @property
    def stderr_truncated(self) -> bool:
        return False

    def close(self) -> None:
        if not self._session_id:
            return
        headers = self._request_headers(method=None, name=None)
        request = Request(self._url, method="DELETE", headers=headers)
        with suppress(HTTPError, URLError, TimeoutError), urlopen(request, timeout=self._timeout):
            pass
        self._session_id = None

    def __enter__(self) -> StreamableHttpMCPClient:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def _post(
        self,
        message: dict[str, Any],
        *,
        method: str,
        name: str | None,
        request_id: int | None,
        allow_empty: bool = False,
    ) -> tuple[bytes, dict[str, str]]:
        body = json.dumps(message, separators=(",", ":")).encode("utf-8")
        request = Request(
            self._url,
            data=body,
            method="POST",
            headers=self._request_headers(method=method, name=name),
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                payload = response.read(self._max_output_bytes + 1)
                if len(payload) > self._max_output_bytes:
                    raise MCPClientError("MCP HTTP response exceeded scan.maxOutputBytes")
                headers = {key.lower(): value for key, value in response.headers.items()}
                if allow_empty and not payload:
                    return b"", headers
                content_type = response.headers.get_content_type()
                if content_type == "text/event-stream":
                    if request_id is None:
                        return payload, headers
                    payload = _extract_sse_payload(payload, request_id)
                elif content_type != "application/json":
                    raise MCPClientError(
                        "MCP HTTP response must be application/json or text/event-stream; "
                        f"got {content_type!r}"
                    )
                return payload, headers
        except HTTPError as exc:
            detail = exc.read(self._max_output_bytes).decode("utf-8", errors="replace")
            raise MCPClientError(f"MCP HTTP {exc.code} for {method}: {detail}") from exc
        except (URLError, TimeoutError) as exc:
            raise MCPClientError(f"MCP HTTP request failed for {method}: {exc}") from exc

    def _request_headers(self, method: str | None, name: str | None) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            **self._headers,
        }
        if self._session_id:
            headers["MCP-Session-Id"] = self._session_id
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        if method:
            headers["Mcp-Method"] = method
        if name:
            headers["Mcp-Name"] = name
        return headers


def _request_name(params: dict[str, Any]) -> str | None:
    for key in ("name", "uri"):
        value = params.get(key)
        if isinstance(value, str):
            return value
    return None


def _parse_http_message(payload: bytes, request_id: int, max_bytes: int) -> dict[str, Any]:
    if len(payload) > max_bytes:
        raise MCPClientError("MCP HTTP response exceeded scan.maxOutputBytes")
    try:
        message = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MCPClientError("MCP HTTP server returned invalid JSON") from exc
    if not isinstance(message, dict) or message.get("id") != request_id:
        raise MCPClientError("MCP HTTP response did not match the request id")
    return message


def _extract_sse_payload(payload: bytes, request_id: int) -> bytes:
    normalized = payload.replace(b"\r\n", b"\n")
    for block in normalized.split(b"\n\n"):
        data_lines = [line[5:].lstrip() for line in block.splitlines() if line.startswith(b"data:")]
        if not data_lines:
            continue
        candidate = b"\n".join(data_lines)
        try:
            message = json.loads(candidate.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(message, dict) and message.get("id") == request_id:
            return candidate
    raise MCPClientError("MCP SSE response did not contain the matching JSON-RPC response")


def _extract_result(method: str, message: dict[str, Any]) -> dict[str, Any]:
    if "error" in message:
        raise MCPClientError(f"MCP error for {method}: {message['error']}")
    result = message.get("result", {})
    if not isinstance(result, dict):
        raise MCPClientError(f"MCP result for {method} must be an object")
    return result
