"""Audit trail for zenith-charts.

Every meaningful action — data fetch, chart build, LLM planner decision, and API
request — is recorded as a structured JSON line so the whole pipeline is
reviewable after the fact. This matters for a financial product: you can answer
"where did this number come from, when, and which model/route produced it?"

Records are appended to backend/logs/audit-YYYY-MM-DD.jsonl and also emitted to
the standard logger. The file is append-only JSONL (one event per line) so it's
easy to grep, tail, or load into a tool later.

Each event has at minimum: ts (UTC ISO), kind, and an event_id; callers add
context fields. Use new_trace_id() to correlate all events from one request.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone

logger = logging.getLogger("zenith_charts.audit")

_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
_lock = threading.Lock()


def new_trace_id() -> str:
    """Correlation id for all events belonging to one request."""
    return uuid.uuid4().hex[:12]


def _log_path() -> str:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return os.path.join(_LOG_DIR, f"audit-{day}.jsonl")


def read_recent(limit: int = 100) -> list[dict]:
    """Return the most recent audit events from today's log (newest first)."""
    path = _log_path()
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        lines = fh.readlines()[-limit:]
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return list(reversed(out))


def audit_event(kind: str, **fields) -> dict:
    """Record one audit event. Never raises — auditing must not break a request."""
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event_id": uuid.uuid4().hex[:12],
        "kind": kind,
        **fields,
    }
    try:
        with _lock:
            os.makedirs(_LOG_DIR, exist_ok=True)
            with open(_log_path(), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, default=str) + "\n")
    except Exception as exc:  # pragma: no cover - logging must not crash callers
        logger.warning("audit write failed: %s", exc)
    logger.info("audit %s %s", kind, {k: v for k, v in fields.items() if k != "trace_id"})
    return record
