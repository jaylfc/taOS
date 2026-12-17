"""kilo serve side of the bridge: session create, prompt_async, /event stream.

Drives the headless kilo server at http://127.0.0.1:5899 (loopback only;
started by kilo-serve.service from install_kilo.sh). The three endpoints
match the server API the repo's adapter layer already drives for the
upstream project:

    POST /session                        create a session, returns {"id": ...}
    POST /session/{id}/prompt_async     fire a turn (200/204 = accepted)
    GET  /event                         SSE stream of session events

One taOS conversation maps to one kilo session, reused across turns
(main.py keeps the map). A connect failure to kilo serve surfaces as a
clear error reply, never a hang.
"""
from __future__ import annotations

import json
import logging
from typing import AsyncIterator

import httpx

logger = logging.getLogger("kilo-bridge.kilo")

#: Status codes prompt_async answers on success.
PROMPT_OK_STATUS = (200, 204)


def parse_sse_line(line: str) -> dict | None:
    """Parse one SSE ``data:`` line into an event dict; None when not data.

    Pure: no I/O. Comment lines (``:``), event/id/retry fields, and blank
    lines return None; unparseable JSON returns None (logged at debug).
    """
    line = line.strip()
    if not line.startswith("data:"):
        return None
    raw = line[len("data:"):].strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.debug("kilo SSE: non-JSON line: %r", raw)
        return None


class KiloClient:
    """Drives one kilo serve instance."""

    def __init__(self, base_url: str, turn_timeout: float = 1800.0) -> None:
        self._base = base_url.rstrip("/")
        self._turn_timeout = turn_timeout
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    connect=10.0,
                    read=self._turn_timeout,
                    write=30.0,
                    pool=30.0,
                ),
            )
        return self._client

    # ---------------------------------------------------------------- session

    async def ensure_session(self, title: str) -> str:
        """Create a kilo session; returns its id. Caller decides reuse."""
        client = await self._get_client()
        resp = await client.post(f"{self._base}/session", json={"title": title})
        resp.raise_for_status()
        data = resp.json()
        session_id = data.get("id") or (data.get("info") or {}).get("id") or ""
        if not session_id:
            raise ValueError(f"kilo /session returned no id: {data!r}")
        logger.debug("created kilo session %s", session_id)
        return session_id

    # ---------------------------------------------------------------- prompt

    async def prompt_async(self, session_id: str, text: str) -> bool:
        """Fire one user turn; True when kilo accepted it."""
        client = await self._get_client()
        body = {
            "parts": [{"type": "text", "text": text}],
        }
        resp = await client.post(
            f"{self._base}/session/{session_id}/prompt_async", json=body,
        )
        return resp.status_code in PROMPT_OK_STATUS

    # ---------------------------------------------------------------- stream

    async def open_event_stream(self):
        """Return the GET /event stream context manager (caller: async with).

        The caller opens the stream BEFORE firing prompt_async so events
        that fire immediately after the 204 are not missed.
        """
        client = await self._get_client()
        return client.stream("GET", f"{self._base}/event", timeout=None)

    async def iter_events(self, stream) -> AsyncIterator[dict]:
        """Yield parsed event dicts from an open /event stream."""
        async for line in stream.aiter_lines():
            evt = parse_sse_line(line)
            if evt is not None:
                yield evt

    # ---------------------------------------------------------------- lifecycle

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None
