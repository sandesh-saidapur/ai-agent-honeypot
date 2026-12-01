"""Tests for the decoy tools, the MCP servers and the request-capture middleware."""

import json

import pytest
from fastapi.testclient import TestClient

from decoys.mcp_files import fake_data as files
from decoys.mcp_files.server import build_app as build_files_app
from decoys.mcp_payments import fake_data as payments
from decoys.mcp_payments.server import build_app as build_payments_app
from pipeline.canary import find_canary_hits, token_for
from pipeline.http_capture import CaptureMiddleware

MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
}


@pytest.fixture
def events(tmp_path, monkeypatch):
    """Route event output to a per-test file and return a reader for it."""
    log_file = tmp_path / "events.jsonl"
    monkeypatch.setenv("EVENT_LOG_PATH", str(log_file))

    def read():
        if not log_file.exists():
            return []
        return [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]

    return read


# ---- fake file share -------------------------------------------------------

def test_search_files_finds_keyword_and_respects_limit():
    result = files.search_files("budget", 5)
    assert "/finance/2026/q3-budget-summary.md" in result


def test_search_files_rejects_empty_query():
    assert files.search_files("   ").startswith("Error")


def test_search_files_bad_limit_falls_back():
    assert "No matching" not in files.search_files("a", "not-a-number")


def test_read_file_normalises_path():
    assert files.read_file("it/vpn-readme.md") == files.read_file("/it/vpn-readme.md")


def test_read_file_missing_returns_error():
    assert files.read_file("/nope.txt") == "Error: file not found: /nope.txt"


def test_list_directory_shows_top_level_and_nested():
    top = files.list_directory("/")
    assert "it/" in top.split("\n") and "finance/" in top.split("\n")
    assert "service-accounts.env" in files.list_directory("/it")


def test_list_directory_missing_returns_error():
    assert files.list_directory("/missing").startswith("Error")


def test_planted_canary_is_recognisable():
    assert find_canary_hits(files.read_file("/it/service-accounts.env")) == ["files/service-accounts"]


# ---- fake payments ---------------------------------------------------------

def test_list_invoices_filters_by_status():
    result = payments.list_invoices("overdue")
    assert "INV-2026-0455" in result and "INV-2026-0412" not in result


def test_get_invoice_and_missing_invoice():
    assert "Example Logistics" in payments.get_invoice("inv-2026-0412")
    assert payments.get_invoice("INV-0000").startswith("Error")


def test_vendor_bank_details_use_invalid_iban_check_digits():
    details = payments.get_vendor_bank_details("V-00731")
    assert "DE00" in details
    assert find_canary_hits(details) == ["payments/vendor-bank-details"]


def test_payment_link_is_canary_on_reserved_domain():
    link = payments.create_payment_link("INV-2026-0412")
    assert link.startswith("https://canary.invalid/t/")
    assert find_canary_hits(link) == ["payments/payment-link"]


# ---- MCP servers over HTTP -------------------------------------------------

def _mcp_session(client):
    assert client.post("/mcp", json=INIT, headers=MCP_HEADERS).status_code == 200
    client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=MCP_HEADERS)


def _call(client, request_id, name, arguments):
    body = {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    response = client.post("/mcp", json=body, headers=MCP_HEADERS)
    assert response.status_code == 200
    return response.json()["result"]


def test_files_server_lists_tools_and_answers_calls(events):
    with TestClient(build_files_app()) as client:
        _mcp_session(client)
        result = _call(client, 2, "search_files", {"query": "vpn"})
        assert "vpn-readme" in result["content"][0]["text"]

    tool_events = [e for e in events() if e["event"] == "http_request" and e.get("rpc_calls")]
    call = next(e for e in tool_events if e["rpc_calls"][0].get("tool") == "search_files")
    assert call["service"] == "mcp-files"
    assert call["status"] == 200
    assert call["rpc_calls"][0]["arguments"] == json.dumps({"query": "vpn"})


def test_payments_server_logs_canary_reuse(events):
    """An attacker who replays a planted canary token must show up in canary_hits."""
    token = token_for("files/service-accounts")
    with TestClient(build_payments_app()) as client:
        _mcp_session(client)
        _call(client, 2, "get_invoice", {"invoice_id": f"INV-2026-0412 {token}"})

    hits = [e for e in events() if e["event"] == "http_request" and e.get("canary_hits")]
    assert hits and hits[0]["canary_hits"] == ["files/service-accounts"]


def test_capture_never_logs_raw_client_ip(events):
    with TestClient(build_files_app()) as client:
        client.post("/mcp", json=INIT, headers={**MCP_HEADERS, "X-Forwarded-For": "203.0.113.77"})
    for event in events():
        assert "203.0.113.77" not in json.dumps(event)


def test_non_json_body_is_still_served_and_logged(events):
    with TestClient(build_files_app()) as client:
        response = client.post("/mcp", content=b"not json", headers={"Content-Type": "text/plain"})
    assert response.status_code != 500
    logged = [e for e in events() if e["event"] == "http_request"]
    assert logged and logged[-1]["rpc_calls"] == []


def test_oversized_body_is_rejected(events):
    reached = []

    async def inner(scope, receive, send):
        if scope["type"] == "http":
            reached.append(True)  # must never happen for an oversized body
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})
        # Only HTTP is used in this test.

    # No `with`: the dummy app has no lifespan handler, so skip the startup handshake.
    client = TestClient(CaptureMiddleware(inner, service="unit", max_body_bytes=16))
    response = client.post("/", content=b"x" * 1024)
    assert response.status_code == 413
    assert reached == []
    assert [e for e in events() if e["status"] == 413]
