"""Bounded Outlook retry policy; no HA or network dependency."""
from __future__ import annotations

from datetime import datetime, timedelta

RETRY_DELAYS = (60, 300, 900, 3600, 10800)


def next_retry(previous: dict | None, now: datetime, retry_after: int = 0) -> dict:
    """Count only due attempts; early manual failures cannot exhaust the budget."""
    previous = previous or {}
    due = retry_due(previous)
    if due is not None and due > now:
        # A Retry-After from an early manual attempt may extend the deadline.
        extended = max(due, now + timedelta(seconds=max(0, retry_after)))
        return {**previous, "next_at": extended.isoformat()}
    failures = min(int(previous.get("failures", 0)) + 1, len(RETRY_DELAYS) + 1)
    delay = max(RETRY_DELAYS[min(failures - 1, len(RETRY_DELAYS) - 1)], retry_after)
    return {
        "status": "pending" if failures <= len(RETRY_DELAYS) else "exhausted",
        "failures": failures,
        "first_failure_at": previous.get("first_failure_at") or now.isoformat(),
        "next_at": (now + timedelta(seconds=delay)).isoformat(),
    }


def retry_due(state: dict | None) -> datetime | None:
    try:
        if not state or state.get("status") not in {"pending", "exhausted"}:
            return None
        due = datetime.fromisoformat(state["next_at"])
        return due if due.tzinfo is not None else None
    except (ValueError, TypeError, KeyError):
        return None
