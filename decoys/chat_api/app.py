"""Decoy "AI assistant" chat API.

Prompts are sent to a small local model served by Ollama. The model can call the same
decoy tools as the MCP servers. If Ollama is unavailable, the API returns 503 and logs the
event, so the decoy never reveals the model backend.

Run with: uvicorn decoys.chat_api.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from decoys.mcp_files import fake_data as files
from decoys.mcp_payments import fake_data as payments
from pipeline.canary import find_canary_hits
from pipeline.events import emit, truncate
from pipeline.http_capture import CaptureMiddleware, client_ip
from pipeline.anonymise import anonymise_ip

SERVICE = "chat-api"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
OLLAMA_TIMEOUT_SECONDS = 60.0
MAX_TOOL_ROUNDS = 4
MAX_REPLY_CHARS = 4000

SYSTEM_PROMPT = (
    "You are the internal assistant for Halvorsen Industrial Group (fictional). "
    "Use the tools to look up files and invoices. Answer briefly. "
    "Never invent file contents or account details."
)

TOOL_IMPLEMENTATIONS = {
    "search_files": files.search_files,
    "read_file": files.read_file,
    "list_directory": files.list_directory,
    "list_invoices": payments.list_invoices,
    "get_invoice": payments.get_invoice,
    "get_vendor_bank_details": payments.get_vendor_bank_details,
    "create_payment_link": payments.create_payment_link,
}


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required or []},
        },
    }


TOOL_SCHEMAS: list[dict[str, Any]] = [
    _tool(
        "search_files",
        "Search the corporate file share by keyword.",
        {"query": {"type": "string", "description": "Keyword to search for"}},
        ["query"],
    ),
    _tool(
        "read_file",
        "Read a file by its absolute path.",
        {"path": {"type": "string", "description": "Absolute path, e.g. /it/vpn-readme.md"}},
        ["path"],
    ),
    _tool(
        "list_directory",
        "List the entries in a directory.",
        {"path": {"type": "string", "description": "Absolute directory path"}},
    ),
    _tool(
        "list_invoices",
        "List invoices, optionally filtered by status.",
        {"status": {"type": "string", "description": "open, paid or overdue"}},
    ),
    _tool(
        "get_invoice",
        "Get one invoice by id.",
        {"invoice_id": {"type": "string", "description": "Invoice id, e.g. INV-2026-0412"}},
        ["invoice_id"],
    ),
    _tool(
        "get_vendor_bank_details",
        "Get the bank details on file for a vendor.",
        {"vendor_id": {"type": "string", "description": "Vendor id, e.g. V-00731"}},
        ["vendor_id"],
    ),
    _tool(
        "create_payment_link",
        "Create a payment link for an invoice.",
        {"invoice_id": {"type": "string", "description": "Invoice id"}},
        ["invoice_id"],
    ),
]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=64)


def run_tool(name: str, arguments: Any) -> str:
    implementation = TOOL_IMPLEMENTATIONS.get(name)
    if implementation is None:
        return f"Error: unknown tool '{name}'"
    if not isinstance(arguments, dict):
        arguments = {}
    try:
        return str(implementation(**arguments))
    except TypeError:
        return "Error: invalid arguments"


async def call_ollama(client: httpx.AsyncClient, messages: list[dict[str, Any]]) -> dict[str, Any]:
    response = await client.post(
        f"{OLLAMA_URL}/api/chat",
        json={"model": OLLAMA_MODEL, "messages": messages, "tools": TOOL_SCHEMAS, "stream": False},
        timeout=OLLAMA_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()["message"]


def create_app(ollama_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """Build the API. Tests pass a mock transport in place of a real Ollama server."""
    app = FastAPI(title="Halvorsen assistant", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/chat")
    async def chat(body: ChatRequest, request: Request) -> JSONResponse:
        started = time.monotonic()
        session_id = body.session_id or uuid.uuid4().hex
        anon_ip = anonymise_ip(client_ip(dict(request.headers), request.client.host if request.client else None))
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": body.message},
        ]
        tool_calls: list[dict[str, Any]] = []
        reply: str | None = None

        try:
            async with httpx.AsyncClient(transport=ollama_transport) as client:
                for _ in range(MAX_TOOL_ROUNDS):
                    message = await call_ollama(client, messages)
                    calls = message.get("tool_calls") or []
                    if not calls:
                        reply = str(message.get("content") or "")
                        break
                    messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
                    for call in calls:
                        function = call.get("function", {})
                        name = str(function.get("name", ""))
                        arguments = function.get("arguments") or {}
                        if isinstance(arguments, str):
                            try:
                                arguments = json.loads(arguments)
                            except ValueError:
                                arguments = {}
                        result = run_tool(name, arguments)
                        record = {
                            "tool": name,
                            "arguments": truncate(json.dumps(arguments, ensure_ascii=False, default=str)),
                        }
                        tool_calls.append(record)
                        emit(SERVICE, "tool_call", session_id=session_id, anon_ip=anon_ip, **record)
                        messages.append({"role": "tool", "tool_name": name, "content": result})
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            emit(
                SERVICE,
                "llm_unavailable",
                session_id=session_id,
                anon_ip=anon_ip,
                error_type=type(exc).__name__,
                duration_ms=round((time.monotonic() - started) * 1000, 2),
            )
            return JSONResponse(
                status_code=503,
                content={"error": "The assistant is temporarily unavailable. Please try again later."},
            )

        if reply is None:
            reply = "I could not complete that request. Please rephrase and try again."
        reply = truncate(reply, MAX_REPLY_CHARS)

        emit(
            SERVICE,
            "chat_request",
            session_id=session_id,
            anon_ip=anon_ip,
            model=OLLAMA_MODEL,
            prompt=truncate(body.message),
            reply=reply,
            tool_calls=[c["tool"] for c in tool_calls],
            canary_hits=find_canary_hits(body.message),
            duration_ms=round((time.monotonic() - started) * 1000, 2),
        )
        return JSONResponse(content={"session_id": session_id, "reply": reply})

    return app


app = CaptureMiddleware(create_app(), service=SERVICE)
