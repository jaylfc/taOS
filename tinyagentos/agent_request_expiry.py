"""Expire pending agent auth requests and scope requests past a TTL.

The default is 14 days. ``TAOS_AGENT_REQUEST_TTL_DAYS`` overrides it with a
positive number of days (fractions allowed). An empty, non-numeric, zero, or
negative value keeps the default, so a bad setting cannot expire every row.

Expiry changes ``status`` to ``expired``. Rows are not deleted. A timestamp
that cannot be parsed is left pending: unknown is not treated as dead.
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timedelta, timezone

DEFAULT_TTL_DAYS = 14
ENV_TTL_DAYS = "TAOS_AGENT_REQUEST_TTL_DAYS"

_TABLES = ("auth_requests", "agent_scope_requests")

_PENDING_SQL = {
    "auth_requests": "SELECT id, created_ts FROM auth_requests WHERE status = 'pending'",
    "agent_scope_requests": (
        "SELECT id, created_ts FROM agent_scope_requests WHERE status = 'pending'"
    ),
}

_EXPIRE_SQL = {
    "auth_requests": (
        "UPDATE auth_requests SET status = 'expired', decided_ts = ?, decided_by = 'expiry' "
        "WHERE status = 'pending' AND id IN ({placeholders}) RETURNING id"
    ),
    "agent_scope_requests": (
        "UPDATE agent_scope_requests SET status = 'expired', decided_ts = ?, "
        "decided_by = 'expiry' WHERE status = 'pending' AND id IN ({placeholders}) "
        "RETURNING id"
    ),
}


def _cutoff() -> datetime | None:
    """Return the expiry cutoff, or None when the configured TTL is unrepresentable."""
    try:
        return datetime.now(timezone.utc) - pending_ttl()
    except (OverflowError, ValueError):
        return None


def pending_ttl() -> timedelta:
    """TTL for a still-pending agent request. Read on each call."""
    raw = os.environ.get(ENV_TTL_DAYS, "")
    text = "" if raw is None else str(raw).strip()
    if not text:
        return timedelta(days=DEFAULT_TTL_DAYS)
    try:
        days = float(text)
    except ValueError:
        return timedelta(days=DEFAULT_TTL_DAYS)
    if not math.isfinite(days) or days <= 0:
        return timedelta(days=DEFAULT_TTL_DAYS)
    try:
        ttl = timedelta(days=days)
        # Also test the subtraction expire_pending() performs: a TTL that
        # cannot be represented relative to *now* is as unusable as one that
        # cannot be built as a timedelta (both used to raise OverflowError).
        datetime.now(timezone.utc) - ttl
    except (OverflowError, ValueError):
        return timedelta(days=DEFAULT_TTL_DAYS)
    if ttl <= timedelta(0):
        return timedelta(days=DEFAULT_TTL_DAYS)
    return ttl


def _parse_created(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


async def stale_pending_ids(db, table: str) -> list[str]:
    """Return the ids of pending rows in *table* that are at least one TTL old.

    Read-only: callers that expire rows should take a per-request lock between
    this scan and expire_ids() so an in-flight approval/denial cannot race the
    expiry write. *table* is one of the two known request tables, never caller
    input.
    """
    if table not in _TABLES:
        raise ValueError(f"unknown request table {table!r}")
    cutoff = _cutoff()
    if cutoff is None:
        return []
    cursor = await db.execute(_PENDING_SQL[table])
    rows = await cursor.fetchall()
    stale: list[str] = []
    for row in rows:
        created = _parse_created(row["created_ts"])
        if created is not None and created <= cutoff:
            stale.append(row["id"])
    return stale


async def expire_ids(db, table: str, ids: list[str]) -> list[str]:
    """Flip the still-pending subset of *ids* in *table* to expired.

    Conditional on ``status = 'pending'`` so a row already accepted, refused or
    expired by another writer is untouched (not overwritten, not returned).
    """
    if table not in _TABLES:
        raise ValueError(f"unknown request table {table!r}")
    ids = [rid for rid in ids if rid]
    if not ids:
        return []
    now = datetime.now(timezone.utc).isoformat()
    flipped: list[str] = []
    expire_sql = _EXPIRE_SQL[table]
    for start in range(0, len(ids), 400):
        chunk = ids[start : start + 400]
        placeholders = ",".join("?" * len(chunk))
        cur = await db.execute(
            expire_sql.format(placeholders=placeholders),
            (now, *chunk),
        )
        got = await cur.fetchall()
        flipped.extend(item["id"] for item in got)
    if flipped:
        await db.commit()
    return flipped


async def expire_pending(db, table: str) -> list[str]:
    """Flip pending rows in *table* that are at least one TTL old.

    Returns the ids this call actually changed. *table* is one of the two
    known request tables, never caller input.
    """
    stale = await stale_pending_ids(db, table)
    if not stale:
        return []
    return await expire_ids(db, table, stale)
