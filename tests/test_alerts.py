"""Tests for the alert rules and the incremental alerter run."""

import json

from pipeline.alerts import detect, run


def _write(path, records):
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")


def _http(ts, ip="203.0.113.0/24", service="mcp-files", **extra):
    return {"ts": ts, "service": service, "event": "http_request", "anon_ip": ip, **extra}


def test_canary_reuse_raises_high_alert():
    alerts = detect([_http("2026-12-01T10:00:00+00:00", canary_hits=["files/service-accounts"])])
    canary = [a for a in alerts if a["rule"] == "canary_reuse"]
    assert canary and canary[0]["severity"] == "high"
    assert canary[0]["labels"] == ["files/service-accounts"]


def test_burst_threshold_is_respected():
    events = [_http("2026-12-01T10:00:00+00:00") for _ in range(5)]
    assert [a for a in detect(events, burst_threshold=5) if a["rule"] == "request_burst"]
    assert not [a for a in detect(events, burst_threshold=6) if a["rule"] == "request_burst"]


def test_run_is_incremental_and_never_rereads_alerts(tmp_path, monkeypatch):
    monkeypatch.setenv("EVENT_LOG_PATH", str(tmp_path / "alerter.jsonl"))
    _write(
        tmp_path / "chat-api.jsonl",
        [_http("2026-12-01T10:00:00+00:00", "198.51.100.0/24", "chat-api", canary_hits=["payments/payment-link"])],
    )

    first = run(tmp_path)
    assert [a["rule"] for a in first] == ["canary_reuse"]

    # A second run with no new events must not repeat the alert.
    assert run(tmp_path) == []

    # A new event is picked up, and the alerter's own output is not treated as input.
    with (tmp_path / "chat-api.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(_http("2026-12-01T11:00:00+00:00", "198.51.100.0/24", "chat-api")) + "\n")
    assert run(tmp_path) == []

    alert_lines = (tmp_path / "alerter.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(alert_lines) == 1
    assert json.loads(alert_lines[0])["event"] == "alert"


def test_run_handles_empty_logs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("EVENT_LOG_PATH", str(tmp_path / "alerter.jsonl"))
    assert run(tmp_path) == []
    assert not (tmp_path / "alerts-state.json").exists()
