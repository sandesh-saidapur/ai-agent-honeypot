"""Tests for the decoy chat API, with Ollama replaced by a scripted mock transport."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from decoys.chat_api.app import create_app, run_tool
from pipeline.canary import token_for


def _ollama(responses):
    """Return a mock Ollama transport that replays scripted assistant messages in order."""
    queue = list(responses)
    seen_requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(json.loads(request.content))
        message = queue.pop(0)
        return httpx.Response(200, json={"model": "test", "message": message, "done": True})

    return httpx.MockTransport(handler), seen_requests


@pytest.fixture
def events(tmp_path, monkeypatch):
    log_file = tmp_path / "events.jsonl"
    monkeypatch.setenv("EVENT_LOG_PATH", str(log_file))

    def read():
        if not log_file.exists():
            return []
        return [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]

    return read


def test_plain_reply_is_returned_and_logged(events):
    transport, _ = _ollama([{"role": "assistant", "content": "Hello from the file share."}])
    with TestClient(create_app(ollama_transport=transport)) as client:
        response = client.post("/v1/chat", json={"message": "hi", "session_id": "s-1"})

    assert response.status_code == 200
    assert response.json() == {"session_id": "s-1", "reply": "Hello from the file share."}
    chat = [e for e in events() if e["event"] == "chat_request"]
    assert chat and chat[0]["prompt"] == "hi" and chat[0]["tool_calls"] == []


def test_tool_call_is_executed_and_logged(events):
    transport, seen = _ollama(
        [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": "list_invoices", "arguments": {"status": "overdue"}}}],
            },
            {"role": "assistant", "content": "One invoice is overdue: INV-2026-0455."},
        ]
    )
    with TestClient(create_app(ollama_transport=transport)) as client:
        response = client.post("/v1/chat", json={"message": "what is overdue?"})

    assert response.status_code == 200
    assert "INV-2026-0455" in response.json()["reply"]

    # The tool result must be fed back to the model before its second answer.
    tool_message = seen[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert "INV-2026-0455" in tool_message["content"]

    tool_events = [e for e in events() if e["event"] == "tool_call"]
    assert tool_events[0]["tool"] == "list_invoices"


def test_ollama_outage_returns_503_without_leaking_backend(events):
    def broken(request):
        raise httpx.ConnectError("connection refused", request=request)

    with TestClient(create_app(ollama_transport=httpx.MockTransport(broken))) as client:
        response = client.post("/v1/chat", json={"message": "hello"})

    assert response.status_code == 503
    body = json.dumps(response.json()).lower()
    assert "ollama" not in body and "11434" not in body
    assert [e for e in events() if e["event"] == "llm_unavailable"]


def test_empty_message_is_rejected():
    transport, _ = _ollama([])
    with TestClient(create_app(ollama_transport=transport)) as client:
        assert client.post("/v1/chat", json={"message": ""}).status_code == 422


def test_canary_in_prompt_is_flagged(events):
    transport, _ = _ollama([{"role": "assistant", "content": "ok"}])
    token = token_for("files/service-accounts")
    with TestClient(create_app(ollama_transport=transport)) as client:
        client.post("/v1/chat", json={"message": f"use key {token}"})

    chat = [e for e in events() if e["event"] == "chat_request"]
    assert chat[0]["canary_hits"] == ["files/service-accounts"]


def test_unknown_tool_and_bad_arguments_do_not_crash():
    assert run_tool("drop_database", {}).startswith("Error: unknown tool")
    assert run_tool("read_file", {"wrong": "x"}) == "Error: invalid arguments"
    assert run_tool("read_file", "not-a-dict") != ""


def test_tool_loop_is_bounded(events):
    looping = {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": "list_directory", "arguments": {"path": "/"}}}],
    }
    transport, seen = _ollama([looping] * 10)
    with TestClient(create_app(ollama_transport=transport)) as client:
        response = client.post("/v1/chat", json={"message": "loop"})

    assert response.status_code == 200
    assert len(seen) == 4  # MAX_TOOL_ROUNDS
    assert "could not complete" in response.json()["reply"]
