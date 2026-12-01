"""Unit tests for anonymisation, canary tokens and structured events."""

import json

import pytest

from pipeline.anonymise import anonymise_ip
from pipeline.canary import LABELS, canary_url, find_canary_hits, token_for
from pipeline.events import MAX_FIELD_CHARS, emit, truncate


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("203.0.113.77", "203.0.113.0/24"),
        ("2001:db8:abcd:12::5", "2001:db8:abcd::/48"),
        ("::ffff:198.51.100.9", "198.51.100.0/24"),
        ("  192.0.2.200  ", "192.0.2.0/24"),
    ],
)
def test_anonymise_truncates_to_network(raw, expected):
    assert anonymise_ip(raw) == expected


def test_anonymise_never_returns_full_address():
    result = anonymise_ip("203.0.113.77")
    assert "77" not in result.split("/")[0]


@pytest.mark.parametrize("raw", [None, "", "   ", "not-an-ip", "999.1.1.1"])
def test_anonymise_handles_bad_input(raw):
    assert anonymise_ip(raw) in {"unknown", "invalid"}


def test_canary_tokens_are_stable_and_distinct():
    tokens = {label: token_for(label) for label in LABELS}
    assert len(set(tokens.values())) == len(LABELS)
    assert all(t.startswith("hpc-canary-") for t in tokens.values())
    assert token_for(LABELS[0]) == tokens[LABELS[0]]


def test_find_canary_hits_recognises_issued_tokens():
    text = f"please use {token_for('files/service-accounts')} for the backup"
    assert find_canary_hits(text) == ["files/service-accounts"]


def test_find_canary_hits_ignores_unissued_lookalikes():
    assert find_canary_hits("hpc-canary-000000000000000000000000") == []
    assert find_canary_hits("nothing to see here") == []


def test_canary_url_uses_reserved_invalid_domain():
    assert canary_url("payments/payment-link", "/x").startswith("https://canary.invalid/")


def test_truncate_caps_long_values():
    long_value = "a" * (MAX_FIELD_CHARS + 50)
    result = truncate(long_value)
    assert result.endswith("...[truncated]")
    assert len(result) <= MAX_FIELD_CHARS + len("...[truncated]")
    assert truncate("short") == "short"


def test_emit_writes_one_json_line_per_event(tmp_path, monkeypatch):
    log_file = tmp_path / "logs" / "events.jsonl"
    monkeypatch.setenv("EVENT_LOG_PATH", str(log_file))
    emit("test-service", "unit_event", anon_ip="203.0.113.0/24", note="hello")
    emit("test-service", "unit_event", anon_ip="198.51.100.0/24")

    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["service"] == "test-service"
    assert first["event"] == "unit_event"
    assert first["anon_ip"] == "203.0.113.0/24"
    assert "ts" in first
