"""Bring an existing shared folder database up to members with fixed ids.

Both steps may run any number of times and may be stopped at any point. No file
is moved: each folder records the directory it already has.
"""
from __future__ import annotations

import logging

from tinyagentos.shared_folder_directory import MACHINE_OWNER

logger = logging.getLogger(__name__)

_COLUMNS = (
    ("shared_folders", "disk_dir", "TEXT"),
    ("shared_folders", "binned_name", "TEXT"),
    ("shared_folders", "binned_at", "REAL"),
    ("folder_access", "moved", "INTEGER NOT NULL DEFAULT 0"),
    # tsk-22mzqu review 2: a folder taken out of a container by hand stays out
    # until an attach clears it (defect 7 of the review).
    ("folder_members", "detached", "INTEGER NOT NULL DEFAULT 0"),
)


async def upgrade_schema(db, safe_label) -> None:
    for table, column, kind in _COLUMNS:
        async with db.execute(f"PRAGMA table_info({table})") as cursor:
            present = {row[1] for row in await cursor.fetchall()}
        if column not in present:
            await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    async with db.execute("SELECT id, name FROM shared_folders WHERE disk_dir IS NULL") as cursor:
        rows = await cursor.fetchall()
    for folder_id, name in rows:
        try:
            directory = safe_label(name)
        except ValueError:
            directory = f"share~{folder_id}"
        await db.execute(
            "UPDATE shared_folders SET disk_dir = ? WHERE id = ?", (directory, folder_id))
    await db.commit()


async def bind_members(store, directory) -> None:
    """Give every folder its owner and match old agent rows.

    The owner is the person recorded since beta.65. A folder without one, or
    whose person is gone, goes to this computer's owner.

    An old row is matched once. A name that means no agent, or more than one,
    stays listed as unknown and is never matched later. The row of a configured
    agent whose identity could not be registered yet waits for the next call.
    """
    db = store._db
    primary = directory.owner_id()

    async def owners():
        if primary:
            await db.execute(
                "UPDATE OR REPLACE folder_members SET member_id = ? "
                "WHERE member_type = 'person' AND member_id = ?", (primary, MACHINE_OWNER))
        async with db.execute(
            "SELECT id, owner_type, owner_name FROM shared_folders f WHERE NOT EXISTS "
            "(SELECT 1 FROM folder_members m WHERE m.folder_id = f.id AND m.is_owner = 1)"
        ) as cursor:
            ownerless = await cursor.fetchall()
        for folder_id, owner_type, recorded in ownerless:
            known = owner_type == "user" and directory.person(recorded) is not None
            await db.execute(
                "INSERT OR REPLACE INTO folder_members "
                "(folder_id, member_type, member_id, permission, subfolder, is_owner) "
                "VALUES (?, 'person', ?, 'change', '', 1)",
                (folder_id, recorded if known else primary or MACHINE_OWNER))

    async with db.execute(
        "SELECT 1 FROM shared_folders f WHERE NOT EXISTS (SELECT 1 FROM folder_members m "
        "WHERE m.folder_id = f.id AND m.is_owner = 1) UNION ALL "
        "SELECT 1 FROM folder_members WHERE member_id = ? AND ? LIMIT 1",
        (MACHINE_OWNER, primary is not None),
    ) as cursor:
        if await cursor.fetchone():
            await store._immediate_write(owners, what="shared folder owners")

    async with db.execute(
        "SELECT folder_id, agent_name, permission FROM folder_access WHERE moved = 0"
    ) as cursor:
        pending = await cursor.fetchall()
    for folder_id, name, permission in pending:
        try:
            found = await directory.match_old_name(name)
            if found is None and await directory.is_waiting_for_id(name):
                continue
        except RuntimeError:  # the registry is not up yet: try again later
            logger.warning("shared folder members not matched yet: registry not started")
            return
        member = ("agent", found[0]) if found else ("unknown", name)
        deployed = int(bool(found) and found[1])
        right = "change" if permission in ("readwrite", "write", "change") else "view"

        async def move(folder_id=folder_id, name=name, member=member, right=right,
                       deployed=deployed):
            await db.execute(
                "INSERT OR IGNORE INTO folder_members "
                "(folder_id, member_type, member_id, permission, deployed) VALUES (?, ?, ?, ?, ?)",
                (folder_id, *member, right, deployed))
            await db.execute(
                "UPDATE folder_access SET moved = 1 WHERE folder_id = ? AND agent_name = ?",
                (folder_id, name))

        await store._immediate_write(move, what="shared folder member")
