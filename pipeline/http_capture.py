"""ASGI middleware that logs every HTTP request reaching a decoy service.

For each request it records the anonymised client network, user agent, path, status and
timing. For MCP JSON-RPC traffic it also records the method, tool name and arguments, and
any canary tokens found in the request body. The raw body is never written to the log.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

from pipeline.anonymise import anonymise_ip
from pipeline.canary import find_canary_hits
from pipeline.events import emit, truncate

MAX_BODY_BYTES = 256 * 1024
MAX_USER_AGENT_CHARS = 200


def client_ip(headers: dict[str, str], peer: str | None) -> str | None:
    """Return the raw client IP.

    X-Forwarded-For is only trusted when TRUST_PROXY_HEADERS=1, which should be set only
    when a reverse proxy you control sits in front of the service. Otherwise a client could
    spoof its own address.
    """
    if os.environ.get("TRUST_PROXY_HEADERS") == "1":
        forwarded = headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return peer


def parse_rpc_calls(body: bytes) -> list[dict[str, Any]]:
    """Extract JSON-RPC method and tool-call details from an MCP request body."""
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return []
    items = data if isinstance(data, list) else [data]
    calls: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or "method" not in item:
            continue
        call: dict[str, Any] = {"rpc_method": str(item.get("method"))}
        params = item.get("params")
        if call["rpc_method"] == "tools/call" and isinstance(params, dict):
            call["tool"] = str(params.get("name", ""))
            call["arguments"] = truncate(json.dumps(params.get("arguments", {}), ensure_ascii=False, default=str))
        calls.append(call)
    return calls


class CaptureMiddleware:
    def __init__(self, app: Any, service: str, max_body_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.service = service
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.monotonic()
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        peer = scope["client"][0] if scope.get("client") else None
        raw_ip = client_ip(headers, peer)

        # Buffer the body so it can be parsed and then replayed to the application.
        chunks: list[bytes] = []
        total = 0
        disconnected = False
        too_large = False
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                disconnected = True
                break
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > self.max_body_bytes:
                too_large = True
                break
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)

        status_holder: dict[str, int | None] = {"status": None}

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
            await send(message)

        if too_large:
            await send({"type": "http.response.start", "status": 413, "headers": []})
            await send({"type": "http.response.body", "body": b"Payload too large"})
        else:
            replayed = False

            async def replay() -> dict[str, Any]:
                nonlocal replayed
                if disconnected:
                    return {"type": "http.disconnect"}
                if not replayed:
                    replayed = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            await self.app(scope, replay, send_wrapper)

        emit(
            self.service,
            "http_request",
            method=scope.get("method"),
            path=scope.get("path"),
            status=status_holder["status"] or (413 if too_large else None),
            duration_ms=round((time.monotonic() - started) * 1000, 2),
            anon_ip=anonymise_ip(raw_ip),
            user_agent=truncate(headers.get("user-agent", ""), MAX_USER_AGENT_CHARS),
            body_bytes=total,
            rpc_calls=parse_rpc_calls(body) if body else [],
            canary_hits=find_canary_hits(body.decode("utf-8", errors="replace")) if body else [],
        )
