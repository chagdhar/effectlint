from __future__ import annotations

import json

import pytest

from effectlint.mcp_client import MCPClientError, _extract_sse_payload


def test_sse_parser_selects_matching_json_rpc_response() -> None:
    notification = json.dumps({"jsonrpc": "2.0", "method": "notifications/progress"})
    response = json.dumps({"jsonrpc": "2.0", "id": 7, "result": {"ok": True}})
    payload = f"data: {notification}\n\ndata: {response}\n\n".encode()
    selected = _extract_sse_payload(payload, 7)
    assert json.loads(selected)["result"] == {"ok": True}


def test_sse_parser_rejects_missing_response() -> None:
    with pytest.raises(MCPClientError, match="matching JSON-RPC response"):
        _extract_sse_payload(b'data: {"jsonrpc":"2.0","id":2}\n\n', 1)
