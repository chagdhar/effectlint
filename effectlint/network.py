from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Any


class NetworkBlocked(PermissionError):
    """Raised after an outbound connection is recorded and blocked."""


def install_network_observer(mode: str = "block-external") -> None:
    """Record Python TCP connection attempts and optionally block external hosts.

    This observer instruments Python's socket module. It is evidence collection,
    not a kernel security boundary, and cannot observe native extensions or child
    processes that bypass Python's socket functions.
    """

    log_path_value = os.environ.get("EFFECTLINT_NETWORK_LOG")
    if not log_path_value or mode == "off":
        return
    if mode not in {"block-external", "observe"}:
        raise ValueError(f"Unsupported network observer mode: {mode}")

    log_path = Path(log_path_value)
    real_create_connection = socket.create_connection
    real_connect = socket.socket.connect

    def log(address: Any) -> None:
        host: str
        port: int | str | None
        if isinstance(address, tuple) and address:
            host = str(address[0])
            port = address[1] if len(address) > 1 else None
        else:
            host = str(address)
            port = None
        record = {"host": host, "port": port}
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")

    def external(address: Any) -> bool:
        host = str(address[0] if isinstance(address, tuple) else address)
        return host not in {"127.0.0.1", "localhost", "::1"}

    def observed_create_connection(
        address: Any,
        *args: Any,
        **kwargs: Any,
    ) -> socket.socket:
        log(address)
        if mode == "block-external" and external(address):
            raise NetworkBlocked(f"EffectLint blocked network connection to {address!r}")
        return real_create_connection(address, *args, **kwargs)

    def observed_connect(sock: socket.socket, address: Any) -> None:
        log(address)
        if mode == "block-external" and external(address):
            raise NetworkBlocked(f"EffectLint blocked network connection to {address!r}")
        real_connect(sock, address)

    socket.create_connection = observed_create_connection
    socket.socket.connect = observed_connect  # type: ignore[assignment]
