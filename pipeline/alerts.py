"""Rule-based alerting over the honeypot event logs.

Each run reads only events newer than the last run (kept in alerts-state.json), applies the
rules below, and writes each alert as an `alert` event to the alerter's own log file. That file
is shipped to OpenSearch like every other log. Alert events are never re-read as input.

Rules:
  canary_reuse   high    a request contained a planted canary token (high-confidence signal)
  request_burst  medium  one anonymised network sent at least BURST_THRESHOLD HTTP requests
                         to one service in this batch

Run: python -m pipeline.alerts --logs-dir /data/logs
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from pipeline.events import emit

SERVICE = "alerter"
STATE_FILE = "alerts-state.json"
BURST_THRESHOLD = 200


def read_new_events(logs_dir: Path, since: str) -> list[dict[str, Any]]:
    """Return non-alert events with a timestamp after `since`. Timestamps are ISO-8601 UTC."""
    events: list[dict[str, Any]] = []
    for path in sorted(logs_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("event") == "alert":
                continue
            if str(record.get("ts", "")) > since:
                events.append(record)
    return events


def detect(events: list[dict[str, Any]], burst_threshold: int = BURST_THRESHOLD) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for record in events:
        if record.get("canary_hits"):
            alerts.append(
                {
                    "rule": "canary_reuse",
                    "severity": "high",
                    "target_service": record.get("service"),
                    "anon_ip": record.get("anon_ip"),
                    "source_ts": record.get("ts"),
                    "labels": record["canary_hits"],
                }
            )

    counts = Counter(
        (record.get("service"), record.get("anon_ip"))
        for record in events
        if record.get("event") == "http_request"
    )
    for (service, anon_ip), count in sorted(counts.items(), key=lambda item: str(item[0])):
        if count >= burst_threshold:
            alerts.append(
                {
                    "rule": "request_burst",
                    "severity": "medium",
                    "target_service": service,
                    "anon_ip": anon_ip,
                    "count": count,
                }
            )
    return alerts


def run(logs_dir: Path, burst_threshold: int = BURST_THRESHOLD) -> list[dict[str, Any]]:
    state_path = logs_dir / STATE_FILE
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    since = str(state.get("since", ""))

    events = read_new_events(logs_dir, since)
    alerts = detect(events, burst_threshold)
    for alert in alerts:
        emit(SERVICE, "alert", **alert)

    if events:
        newest = max(str(record.get("ts", "")) for record in events)
        state_path.write_text(json.dumps({"since": newest}), encoding="utf-8")
    return alerts


def main() -> None:
    parser = argparse.ArgumentParser(description="Run honeypot alert rules over the event logs.")
    parser.add_argument("--logs-dir", type=Path, default=Path("/data/logs"))
    parser.add_argument("--burst-threshold", type=int, default=BURST_THRESHOLD)
    args = parser.parse_args()
    run(args.logs_dir, args.burst_threshold)


if __name__ == "__main__":
    main()
