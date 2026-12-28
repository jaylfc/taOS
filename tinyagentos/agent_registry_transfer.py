"""Move agent registry rows from one controller to another, ids unchanged.

A machine that ran its own controller exports its ``agent_registry`` and
``agent_sponsorship`` rows; the controller it joins imports them. Under the
two-ids law the immutable ``canonical_id`` is kept when an object moves, so
bus seats, taOStalk identities, grants and memory owner ids keep working.

Three steps, each an admin-only route (routes/agent_registry_transfer.py) and a
taosctl verb, because the controller cannot reach back to the source:

1. ``export_registry`` on the source: every row, with a format version.
2. ``import_registry`` on the controller: inserts each row as is, refuses a
   canonical_id that already exists with different fields (and a handle held
   by another active agent), is a no-op for identical rows, never changes a
   handle, and writes nothing at all if any row conflicts.
3. ``mark_moved`` on the source: the rows the controller now holds get status
   ``moved`` and a ``moved_to`` pointer, so the source stops serving them.

Bookkeeping (where a row came from, where it went, its status before the
move) lives in a side table, so the registry schema itself is untouched and a
re-export after the move still carries the original lifecycle status.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from tinyagentos.agent_registry_store import _slugify

EXPORT_FORMAT = "taos-agent-registry-export"
EXPORT_VERSION = 1
MOVED_STATUS = "moved"

# Keys an export row carries that are bookkeeping, not registry fields: the
# importer ignores them when inserting and when comparing.
# Said by an owner on one controller: never exported, and an imported agent is
# not shown until its owner here says so.
_STAYS_HERE = frozenset({"id", "activity_shown"})
# The model-switch tables (activity_model_shown, activity_model_use,
# activity_model_use_route) live in the same database but are separate tables,
# so the registry export - which reads only agent_registry and agent_sponsorship
# - leaves them on this machine, like activity_shown.
BOOKKEEPING_KEYS = frozenset({"imported_from", "moved_to"})
_SPONSORSHIP_KEYS = ("canonical_id", "project_id", "sponsor_contact_id", "created_at")
_MAX_LABEL = 256

TRANSFER_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_registry_transfer (
    canonical_id        TEXT PRIMARY KEY,
    imported_from       TEXT NOT NULL DEFAULT '',
    imported_at         TEXT,
    moved_to            TEXT NOT NULL DEFAULT '',
    moved_at            TEXT,
    status_before_move  TEXT
);
"""


class TransferError(ValueError):
    """The export document is malformed (HTTP 422)."""


class ImportConflict(Exception):
    """One or more rows clash with the controller (HTTP 409). Nothing written."""

    def __init__(self, conflicts: list[dict]):
        super().__init__(f"{len(conflicts)} conflicting row(s)")
        self.conflicts = conflicts


def clean_label(value: object, what: str) -> str:
    """A short single-line label (source machine, controller address)."""
    text = str(value or "").strip()
    if not text or len(text) > _MAX_LABEL or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise TransferError(f"{what} must be 1-{_MAX_LABEL} printable characters")
    return text


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _ensure_table(db) -> None:
    await db.executescript(TRANSFER_SCHEMA)


async def _columns(db) -> list[str]:
    cur = await db.execute("PRAGMA table_info(agent_registry)")
    return [r[1] for r in await cur.fetchall() if r[1] not in _STAYS_HERE]


async def _raw_row(db, columns: list[str], canonical_id: str) -> Optional[dict]:
    cur = await db.execute(
        f"SELECT {', '.join(columns)} FROM agent_registry WHERE canonical_id = ?",
        (canonical_id,),
    )
    row = await cur.fetchone()
    return None if row is None else dict(zip(columns, tuple(row)))


async def transfer_info(store, canonical_id: str) -> dict:
    """The side-table record for one row (empty dict if it never moved)."""
    await _ensure_table(store._db)
    cur = await store._db.execute(
        "SELECT imported_from, moved_to, status_before_move FROM agent_registry_transfer "
        "WHERE canonical_id = ?",
        (canonical_id,),
    )
    row = await cur.fetchone()
    if row is None:
        return {}
    return {"imported_from": row[0], "moved_to": row[1], "status_before_move": row[2]}


async def export_registry(store, source: str) -> dict:
    """Every registry and sponsorship row as a versioned JSON document."""
    db = store._db
    await _ensure_table(db)
    columns = await _columns(db)
    cur = await db.execute(
        f"SELECT {', '.join(columns)} FROM agent_registry ORDER BY id"
    )
    agents = [dict(zip(columns, tuple(r))) for r in await cur.fetchall()]
    cur = await db.execute(
        "SELECT canonical_id, imported_from, moved_to, status_before_move "
        "FROM agent_registry_transfer"
    )
    side = {r[0]: r[1:] for r in await cur.fetchall()}
    for row in agents:
        imported_from, moved_to, before = side.get(row["canonical_id"], ("", "", None))
        row["imported_from"] = imported_from
        row["moved_to"] = moved_to
        if row.get("status") == MOVED_STATUS and before:
            # Export the lifecycle status the row had before it moved, so a
            # re-run of the whole flow after the move is still a no-op.
            row["status"] = before
    cur = await db.execute(
        f"SELECT {', '.join(_SPONSORSHIP_KEYS)} FROM agent_sponsorship "
        "ORDER BY canonical_id, project_id"
    )
    sponsorships = [dict(zip(_SPONSORSHIP_KEYS, tuple(r))) for r in await cur.fetchall()]
    return {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "source": clean_label(source, "source"),
        "exported_at": _now(),
        "agents": agents,
        "sponsorships": sponsorships,
    }


def _validate(doc: dict, columns: list[str]) -> tuple[str, list[dict], list[dict]]:
    if not isinstance(doc, dict) or doc.get("format") != EXPORT_FORMAT:
        raise TransferError(f"not a {EXPORT_FORMAT} document")
    if doc.get("version") != EXPORT_VERSION:
        raise TransferError(
            f"unsupported export version {doc.get('version')!r}; this controller "
            f"reads version {EXPORT_VERSION}"
        )
    source = clean_label(doc.get("source"), "source")
    agents, sponsorships = doc.get("agents"), doc.get("sponsorships", [])
    if not isinstance(agents, list) or not isinstance(sponsorships, list):
        raise TransferError("agents and sponsorships must be lists")
    seen: set[str] = set()
    known = set(columns) | BOOKKEEPING_KEYS
    for row in agents:
        if not isinstance(row, dict):
            raise TransferError("every agent row must be an object")
        cid = row.get("canonical_id")
        if not isinstance(cid, str) or not cid or not row.get("created_ts"):
            raise TransferError("every agent row needs canonical_id and created_ts")
        if cid in seen:
            raise TransferError(f"canonical_id {cid!r} appears twice")
        seen.add(cid)
        unknown = sorted(set(row) - known)
        if unknown:
            # Refuse rather than drop: a field this controller cannot store
            # would be lost silently.
            raise TransferError(f"{cid}: fields this controller does not know: {unknown}")
    for sp in sponsorships:
        if not isinstance(sp, dict) or set(sp) != set(_SPONSORSHIP_KEYS):
            raise TransferError(f"every sponsorship row needs exactly {list(_SPONSORSHIP_KEYS)}")
    return source, agents, sponsorships


async def _plan(store, columns, agents, include_inactive, owner_user_id):
    """Decide each row's outcome without writing; collect every conflict."""
    db = store._db
    rows_out, to_insert, conflicts = [], [], []
    claimed: dict[str, str] = {}
    for src in agents:
        cid = src["canonical_id"]
        row = {k: v for k, v in src.items() if k not in BOOKKEEPING_KEYS}
        if owner_user_id is not None:
            row["user_id"] = owner_user_id
        status = row.get("status") or "active"
        if status == MOVED_STATUS:
            rows_out.append({"canonical_id": cid, "outcome": "skipped_moved"})
            continue
        if status != "active" and not include_inactive:
            rows_out.append({"canonical_id": cid, "outcome": "skipped_inactive"})
            continue
        existing = await _raw_row(db, columns, cid)
        if existing is not None:
            fields = sorted(k for k in row if existing.get(k) != row[k])
            if fields:
                conflicts.append({"canonical_id": cid, "reason": "different_fields",
                                  "fields": fields})
            else:
                rows_out.append({"canonical_id": cid, "outcome": "unchanged"})
            continue
        handle = row.get("handle") or ""
        if handle:
            # Slug match, as the registry's own register path does, so a
            # lookalike spelling (@QuickFix vs @quickfix) also counts as taken.
            # Checked for inactive rows too: a suspended row carrying a handle
            # an active agent here holds would be a reused handle. Within the
            # batch only active rows clash (the source let a revoked row keep
            # a handle that a later agent took over).
            holder = await store.get_by_handle_normalised(handle)
            key = _slugify(handle) or handle
            held_by = holder["canonical_id"] if holder else (
                claimed.get(key) if status == "active" else None)
            if held_by:
                conflicts.append({"canonical_id": cid, "reason": "handle_taken",
                                  "handle": handle, "held_by": held_by})
                continue
            if status == "active":
                claimed[key] = cid
        to_insert.append(row)
        rows_out.append({"canonical_id": cid, "outcome": "imported"})
    return rows_out, to_insert, conflicts


async def _plan_sponsorships(db, sponsorships, wanted: set[str]):
    to_insert, conflicts = [], []
    for sp in sponsorships:
        if sp["canonical_id"] not in wanted:
            continue
        cur = await db.execute(
            "SELECT sponsor_contact_id FROM agent_sponsorship "
            "WHERE canonical_id = ? AND project_id = ?",
            (sp["canonical_id"], sp["project_id"]),
        )
        have = await cur.fetchone()
        if have is None:
            to_insert.append(sp)
        elif have[0] != sp["sponsor_contact_id"]:
            conflicts.append({"canonical_id": sp["canonical_id"], "reason": "sponsorship_differs",
                              "project_id": sp["project_id"]})
    return to_insert, conflicts


async def import_registry(
    store, doc: dict, *, include_inactive: bool = False, owner_user_id: Optional[str] = None
) -> dict:
    """Insert the export's rows with canonical_ids unchanged. All or nothing."""
    db = store._db
    async with store._write_lock:
        await _ensure_table(db)
        columns = await _columns(db)
        source, agents, sponsorships = _validate(doc, columns)
        rows_out, to_insert, conflicts = await _plan(
            store, columns, agents, include_inactive, owner_user_id
        )
        kept = {r["canonical_id"] for r in rows_out if r["outcome"] in ("imported", "unchanged")}
        sp_insert, sp_conflicts = await _plan_sponsorships(db, sponsorships, kept)
        conflicts += sp_conflicts
        if conflicts:
            raise ImportConflict(conflicts)
        now = _now()
        try:
            for row in to_insert:
                keys = list(row)
                await db.execute(
                    f"INSERT INTO agent_registry ({', '.join(keys)}) "
                    f"VALUES ({', '.join('?' for _ in keys)})",
                    [row[k] for k in keys],
                )
                await db.execute(
                    "INSERT INTO agent_registry_transfer (canonical_id, imported_from, imported_at) "
                    "VALUES (?, ?, ?) ON CONFLICT(canonical_id) DO UPDATE SET "
                    "imported_from = excluded.imported_from, imported_at = excluded.imported_at",
                    (row["canonical_id"], source, now),
                )
            for sp in sp_insert:
                await db.execute(
                    f"INSERT INTO agent_sponsorship ({', '.join(_SPONSORSHIP_KEYS)}) "
                    "VALUES (?, ?, ?, ?)",
                    [sp[k] for k in _SPONSORSHIP_KEYS],
                )
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    return {"source": source, "rows": rows_out, "sponsorships_imported": len(sp_insert)}


async def mark_moved(store, controller: str, canonical_ids: list[str]) -> dict:
    """Mark rows the controller now holds as moved; report each row's outcome."""
    controller = clean_label(controller, "controller")
    db = store._db
    rows_out = []
    async with store._write_lock:
        await _ensure_table(db)
        now = _now()
        try:
            for cid in canonical_ids:
                cur = await db.execute(
                    "SELECT status FROM agent_registry WHERE canonical_id = ?", (cid,)
                )
                found = await cur.fetchone()
                if found is None:
                    rows_out.append({"canonical_id": cid, "outcome": "not_found"})
                    continue
                if found[0] == MOVED_STATUS:
                    rows_out.append({"canonical_id": cid, "outcome": "already_moved"})
                    continue
                await db.execute(
                    "UPDATE agent_registry SET status = ? WHERE canonical_id = ? AND status = ?",
                    (MOVED_STATUS, cid, found[0]),
                )
                await db.execute(
                    "INSERT INTO agent_registry_transfer "
                    "(canonical_id, moved_to, moved_at, status_before_move) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(canonical_id) DO UPDATE SET moved_to = excluded.moved_to, "
                    "moved_at = excluded.moved_at, "
                    "status_before_move = excluded.status_before_move",
                    (cid, controller, now, found[0]),
                )
                rows_out.append({"canonical_id": cid, "outcome": "moved"})
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    return {"moved_to": controller, "rows": rows_out}
