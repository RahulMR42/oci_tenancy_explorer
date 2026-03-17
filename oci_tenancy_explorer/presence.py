from __future__ import annotations
"""In-process presence tracking for authenticated Streamlit sessions."""

from datetime import datetime, timedelta, timezone
from threading import Lock

ACTIVE_SESSION_TTL = timedelta(minutes=2)

_LOCK = Lock()
_SESSIONS: dict[str, dict[str, str]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _prune(now: datetime | None = None) -> None:
    current = now or _now()
    expired = [
        session_id
        for session_id, payload in _SESSIONS.items()
        if datetime.fromisoformat(payload["last_seen"]) < current - ACTIVE_SESSION_TTL
    ]
    for session_id in expired:
        _SESSIONS.pop(session_id, None)


def touch_session(session_id: str | None, username: str | None) -> None:
    """Refresh the last-seen timestamp for an authenticated session."""
    if not session_id or not username:
        return
    with _LOCK:
        now = _now()
        _prune(now)
        _SESSIONS[session_id] = {
            "username": username,
            "last_seen": now.isoformat(),
        }


def remove_session(session_id: str | None) -> None:
    """Explicitly remove a session, typically during sign-out or auth loss."""
    if not session_id:
        return
    with _LOCK:
        _SESSIONS.pop(session_id, None)
        _prune()


def active_user_count() -> int:
    """Return the number of currently active, non-expired sessions."""
    with _LOCK:
        _prune()
        return len(_SESSIONS)
