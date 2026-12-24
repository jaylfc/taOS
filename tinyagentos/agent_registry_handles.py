"""Handle lookups and metadata updates of the agent registry store.

Mixed into :class:`tinyagentos.agent_registry_store.AgentRegistryStore`.
"""
from __future__ import annotations

import json
from typing import Optional

import aiosqlite

from tinyagentos.agent_former_handles import FormerHandlesMixin


def _slugify(text: str) -> str:
    from tinyagentos.config import slugify_agent_name

    return slugify_agent_name(text)


def _row_to_dict(row) -> dict:
    from tinyagentos.agent_registry_store import _row_to_dict as convert

    return convert(row)


def _check_reserved_handle(handle: str) -> None:
    from tinyagentos.agent_registry_store import _check_reserved_handle as check

    check(handle)


class RegistryHandlesMixin(FormerHandlesMixin):
    async def get_by_handle(
        self, handle: str, *, status: str = "active", former: bool = False
    ) -> Optional[dict]:
        """Return the oldest entry with *handle* and *status*, or ``None``.

        Used to make internal-identity minting idempotent by handle: when an
        active agent already owns the handle its canonical_id is reused instead
        of registering a duplicate row.  Pass ``status=None`` to match any
        status.

        ``former=True`` is for DELIVERING to an agent, never for deciding who
        owns or may do something: it matches any spelling, prefers a live
        handle, and falls back to a handle an active agent had before a rename.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if former:
            live = (
                await self.get_by_handle(handle)
                or await self.get_by_handle_normalised(handle)
            )
            if live is not None:
                return live
            held = await self._former_holder(handle)
            if held is None or held["status"] != "active":
                return None
            return await self.get(held["canonical_id"])
        if status is None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle = ? ORDER BY id LIMIT 1",
                (handle,),
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle = ? AND status = ? ORDER BY id LIMIT 1",
                (handle, status),
            )
        row = await cursor.fetchone()
        return _row_to_dict(row) if row else None

    async def get_by_handle_normalised(
        self, handle: str, *, status: str = "active"
    ) -> Optional[dict]:
        """Return the oldest entry whose handle SLUGIFIES to *handle*'s slug.

        ``get_by_handle`` is an exact SQL match, which is why one identity can
        exist under two spellings at once: the consent approve path registers
        ``_slugify(identity_claim)`` (``taosmd-dev``) while ``_INTERNAL_AGENTS``
        names the display spelling (``@taOSmd-dev``).  Looking up only the
        spelling we happen to hold misses the other row and mints a duplicate.

        Matching on the slug is direction-free: every spelling of one handle
        maps to the same key, so it does not matter which the caller has.  The
        reverse is impossible to do by string surgery -- ``taosmd-dev`` cannot
        be turned back into ``@taOSmd-dev`` because slugifying discards case.

        The scan is deliberate: the registry holds a handful of rows, there is
        no index on a normalised handle, and correctness here is worth more than
        an index.  Pass ``status=None`` to match any status.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        want = _slugify(handle)
        if not want:
            return None
        if status is None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle != '' ORDER BY id"
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_registry WHERE handle != '' AND status = ? ORDER BY id",
                (status,),
            )
        rows = await cursor.fetchall()
        for row in rows:
            rec = _row_to_dict(row)
            if _slugify(rec.get("handle") or "") == want:
                return rec
        return None

    async def update(
        self,
        canonical_id: str,
        *,
        display_name: Optional[str] = None,
        handle: Optional[str] = None,
        role: Optional[str] = None,
        title: Optional[str] = None,
        capabilities: Optional[list[str]] = None,
    ) -> Optional[dict]:
        """Update mutable metadata fields on *canonical_id*.

        Only the provided (non-None) fields are changed.
        Status, user_id, framework, canonical_id, and timestamps are immutable.
        ``reports_to`` is deliberately NOT settable here: all reporting-line
        changes must go through ``set_reporting`` so the self-report, cycle,
        and manager-exists checks can never be bypassed.
        Returns the updated record, or None if *canonical_id* does not exist.
        """
        if self._db is None:
            raise RuntimeError("AgentRegistryStore not initialised")
        if handle is not None:
            _check_reserved_handle(handle)
        async with self._write_lock:
            record = await self.get(canonical_id)
            if record is None:
                return None

            cols: list[str] = []
            vals: list = []
            if display_name is not None:
                cols.append("display_name = ?")
                vals.append(display_name)
            if handle is not None:
                cols.append("handle = ?")
                vals.append(handle)
            if role is not None:
                cols.append("role = ?")
                vals.append(role)
            if title is not None:
                cols.append("title = ?")
                vals.append(title)
            if capabilities is not None:
                cols.append("capabilities = ?")
                vals.append(json.dumps(capabilities))
            if not cols:
                return record
            vals.append(canonical_id)
            if handle is not None:
                await self.check_handle_free(handle, canonical_id)
            try:
                await self._db.execute(
                    f"UPDATE agent_registry SET {', '.join(cols)} WHERE canonical_id = ?",
                    vals,
                )
            except aiosqlite.IntegrityError as exc:
                if handle is not None:
                    raise ValueError(
                        f"handle {handle!r} is already owned by another active agent"
                    ) from exc
                raise
            # Same transaction as the change: neither lands without the other.
            if handle is not None:
                try:
                    await self._record_rename(canonical_id, record.get("handle") or "", handle)
                except Exception:
                    await self._db.rollback()
                    raise
            await self._db.commit()
            return await self.get(canonical_id)
