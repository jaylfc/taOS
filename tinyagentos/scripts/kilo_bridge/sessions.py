"""Kilo session mapping for the taOS-Kilo bridge.

One kilo session per taOS conversation, created on first use and reused
across turns. The conversation -> session dict is owned by the bridge (its
shape is pinned by tests); this module owns the create-on-first-use logic so
main.py stays inside the 200-line module cap.
"""
from __future__ import annotations

from typing import Awaitable, Callable


class SessionMap:
    """Create-on-first-use kilo sessions, stored in a bridge-owned dict."""

    def __init__(
        self,
        sessions: dict[str, str],
        ensure: Callable[[], Awaitable[str]],
    ) -> None:
        self._sessions = sessions
        self._ensure = ensure

    async def for_conversation(self, conversation_id: str) -> str:
        """Kilo session for a taOS conversation, created on first use."""
        existing = self._sessions.get(conversation_id)
        if existing:
            return existing
        session_id = await self._ensure()
        self._sessions[conversation_id] = session_id
        return session_id
