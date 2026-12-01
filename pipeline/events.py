"""Structured event log: one JSON object per line.

Events go to stdout (for `docker logs`) and, when EVENT_LOG_PATH is set, are appended to
that file. Every service writes its own file so that concurrent writers never interleave.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from typing import Any

MAX_FIELD_CHARS = 2000

_lock = threading.Lock()


def truncate(value: str, limit: int = MAX_FIELD_CHARS) -> str:
    """Cap a free-text field so one request cannot bloat the log."""
    if len(value) <= limit:
        return value
    return value[:limit] + "...[truncated]"


def emit(service: str, event_type: str, **fields: Any) -> dict[str, Any]:
    """Write one event and return the record that was written."""
    record: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "service": service,
        "event": event_type,
        **fields,
    }
    line = json.dumps(record, ensure_ascii=False, default=str)
    with _lock:
        print(line, flush=True)
        path = os.environ.get("EVENT_LOG_PATH")
        if path:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    return record
