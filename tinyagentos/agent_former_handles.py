"""Former handles: a renamed agent keeps its old handle for a while.

A former handle points straight at a canonical id (never at another handle),
so any number of renames is one lookup and a loop cannot form.  For
``HOLD_SECONDS`` it reaches the same agent (delivery only), no other agent can
take it, and it is shown as "formerly".  After that it is forgotten.

Nothing here authorises anything: ownership and grants go by canonical id, and
the exact handle lookups never consult this table unless asked to.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from tinyagentos.config import slugify_agent_name

HOLD_SECONDS = 90 * 86400


def handle_key(handle: str) -> str:
    """One key for every spelling of a handle (sigil and case do not count)."""
    bare = (handle or "").strip().lstrip("@")
    return slugify_agent_name(bare) or bare.casefold()


class HandleReservedError(ValueError):
    """The handle is still held for the agent that used to have it."""


class FormerHandlesMixin:
    """Former-handle storage of ``AgentRegistryStore``."""

    clock = staticmethod(time.time)

    async def _former_holder(self, handle: str) -> dict | None:
        """The unexpired former-handle row for *handle*, with its owner's
        status and name.  A revoked or rejected owner holds nothing."""
        key = handle_key(handle)
        if not key:
            return None
        row = await (
            await self._db.execute(
                "SELECT f.handle, f.canonical_id, f.since, a.status, a.display_name "
                "FROM agent_former_handles f JOIN agent_registry a "
                "ON a.canonical_id = f.canonical_id "
                "WHERE f.handle_key = ? AND f.since > ? "
                "AND a.status NOT IN ('revoked', 'rejected')",
                (key, self.clock() - HOLD_SECONDS),
            )
        ).fetchone()
        if row is None:
            return None
        return dict(zip(("handle", "canonical_id", "since", "status", "display_name"), row))

    async def check_handle_free(self, handle: str, canonical_id: str | None = None) -> None:
        """Raise ``HandleReservedError`` when another agent still holds *handle*."""
        held = await self._former_holder(handle)
        if held is None or held["canonical_id"] == canonical_id:
            return
        until = datetime.fromtimestamp(held["since"] + HOLD_SECONDS, timezone.utc)
        raise HandleReservedError(
            f"handle {handle!r} was the handle of agent {held['display_name'] or held['canonical_id']} "
            f"({held['canonical_id']}) and is held for it until {until:%Y-%m-%d}; "
            "its owner can release it earlier"
        )

    async def handle_taken(self, handle: str) -> bool:
        """True when a new agent cannot have *handle*: live on an active agent
        in any spelling, or still held for one that was renamed."""
        return bool(
            await self.get_by_handle(handle)
            or await self.get_by_handle_normalised(handle)
            or await self._former_holder(handle)
        )

    async def _record_rename(self, canonical_id: str, old: str, new: str) -> None:
        """Write the rename into the caller's open transaction (no commit)."""
        now = self.clock()
        # Renaming back to an own old handle: it is live again, not former.
        # Expired rows go at the same time.
        await self._db.execute(
            "DELETE FROM agent_former_handles WHERE "
            "(handle_key = ? AND canonical_id = ?) OR since <= ?",
            (handle_key(new), canonical_id, now - HOLD_SECONDS),
        )
        old_key = handle_key(old)
        if not old_key or old_key == handle_key(new):
            return
        held = await self._former_holder(old)
        if held is not None and held["canonical_id"] != canonical_id:
            return  # someone else's reservation is never overwritten
        await self._db.execute(
            "INSERT OR REPLACE INTO agent_former_handles "
            "(handle_key, handle, canonical_id, since) VALUES (?, ?, ?, ?)",
            (old_key, old, canonical_id, now),
        )

    async def former_handles_by_agent(self) -> dict[str, list[dict]]:
        """``{canonical_id: [{handle, since, until}]}`` for every unexpired row."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        rows = await (
            await self._db.execute(
                "SELECT f.handle, f.canonical_id, f.since FROM agent_former_handles f "
                "JOIN agent_registry a ON a.canonical_id = f.canonical_id "
                "WHERE f.since > ? AND a.status NOT IN ('revoked', 'rejected') "
                "ORDER BY f.since, f.rowid",
                (self.clock() - HOLD_SECONDS,),
            )
        ).fetchall()
        out: dict[str, list[dict]] = {}
        for handle, canonical_id, since in rows:
            out.setdefault(canonical_id, []).append(
                {"handle": handle, "since": since, "until": since + HOLD_SECONDS}
            )
        return out

    async def former_handles(self, canonical_id: str) -> list[dict]:
        return (await self.former_handles_by_agent()).get(canonical_id, [])

    async def release_former_handle(self, canonical_id: str, handle: str) -> bool:
        """Give up a former handle early.  False when this agent does not hold it."""
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        async with self._write_lock:
            cur = await self._db.execute(
                "DELETE FROM agent_former_handles WHERE handle_key = ? AND canonical_id = ?",
                (handle_key(handle), canonical_id),
            )
            await self._db.commit()
            return cur.rowcount > 0
