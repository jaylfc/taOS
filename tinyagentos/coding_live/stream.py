"""Adds coding session changes to the device event stream.

Session state is kept per connection, never in the per-owner replay buffer, so
a device without the right cannot be replayed what a sibling device saw. Every
connection that holds the right starts with a snapshot, which is how a resume
catches up, removals included. These frames carry no ``id:`` line and so leave
``Last-Event-ID`` to the agent events.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from tinyagentos.coding_live.agent_sessions import sessions_with_agents
from tinyagentos.device_auth import extract_bearer
from tinyagentos.device_scopes import AGENTS_READ, SESSIONS_READ, effective_scopes

logger = logging.getLogger(__name__)


def _frame(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


class _SessionFeed:
    def __init__(self, request, owner_id: str):
        self.request = request
        self.owner_id = owner_id
        self.sent: dict[str, dict] | None = None

    async def _allowed(self, needed: set[str] | None = None) -> bool:
        token = extract_bearer(self.request)
        if not token:
            return False
        device = await self.request.app.state.device_store.get_by_token(token)
        return (
            device is not None
            and device["user_id"] == self.owner_id
            and (needed or {AGENTS_READ, SESSIONS_READ}) <= effective_scopes(device)
        )

    async def frames(self) -> list[bytes]:
        if not await self._allowed():
            self.sent = None
            return []
        rows = await sessions_with_agents(self.request.app.state, self.owner_id)
        now = {r["id"]: r for r in rows}
        before, self.sent = self.sent, now
        if before is None:
            out = [_frame("coding_sessions.snapshot", {"sessions": rows})]
        else:
            out = [_frame("coding_session.upsert", r) for r in rows if before.get(r["id"]) != r]
            out += [_frame("coding_session.remove", {"id": i}) for i in before if i not in now]
        return out

    async def may_pass(self) -> bool:
        """For the other frames of the stream: the device and agents:read."""
        try:
            return await self._allowed({AGENTS_READ})
        except Exception:
            logger.warning("the device right could not be checked", exc_info=True)
            return False

    async def may_send(self) -> bool:
        """Asked before every frame: the right may go while rows are read or
        between two frames. A refusal drops the baseline, so what was not sent
        comes back in a new snapshot."""
        try:
            allowed = await self._allowed()
        except Exception:
            logger.warning("the device right could not be checked", exc_info=True)
            allowed = False
        if not allowed:
            self.sent = None
        return allowed


async def with_session_events(request, owner_id: str, inner, *, poll: float, step: float):
    """``inner``'s frames, unchanged, with session frames between them. Ends
    when ``inner`` ends (revoked device, lost scope, disconnect)."""
    feed = _SessionFeed(request, owner_id)
    pending = reading = None
    due = time.monotonic()
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(anext(inner))
            # Read in its own task: a list that waits on the database must not
            # hold the agent events, or hide that they ended.
            if reading is None and time.monotonic() >= due:
                due = time.monotonic() + poll
                reading = asyncio.ensure_future(feed.frames())
            done, _ = await asyncio.wait(
                {t for t in (pending, reading) if t is not None},
                timeout=step, return_when=asyncio.FIRST_COMPLETED)
            if pending in done:
                task, pending = pending, None
                try:
                    chunk = task.result()
                except StopAsyncIteration:
                    return
                if not await feed.may_pass():
                    return
                yield chunk
            if reading in done:
                task, reading = reading, None
                try:
                    frames = task.result()
                except Exception:
                    # The agent events on this stream do not depend on this list.
                    logger.warning("coding sessions could not be read for the stream", exc_info=True)
                    frames = []
                    feed.sent = None  # what was not sent goes in a new snapshot
                for frame in frames:
                    if not await feed.may_send():
                        break
                    yield frame
    finally:
        left = [t for t in (pending, reading) if t is not None]
        for task in left:
            task.cancel()
        await asyncio.gather(*left, return_exceptions=True)
        await inner.aclose()
