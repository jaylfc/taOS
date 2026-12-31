from __future__ import annotations

import logging
import os
import secrets
import sqlite3
import time
from pathlib import Path

from tinyagentos.base_store import BaseStore
from tinyagentos.shared_folder_directory import Member, SharedFolderDirectory
from tinyagentos.shared_folder_files import split_path
from tinyagentos.shared_folder_members import FolderMembers
from tinyagentos.shared_folder_upgrade import bind_members, upgrade_schema

logger = logging.getLogger(__name__)

FOLDERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS shared_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '',
    owner_type TEXT NOT NULL DEFAULT 'global',
    owner_name TEXT DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS folder_access (
    folder_id INTEGER NOT NULL,
    agent_name TEXT NOT NULL,
    permission TEXT NOT NULL DEFAULT 'read',
    PRIMARY KEY (folder_id, agent_name),
    FOREIGN KEY (folder_id) REFERENCES shared_folders(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS folder_members (
    folder_id INTEGER NOT NULL,
    member_type TEXT NOT NULL,
    member_id TEXT NOT NULL,
    permission TEXT NOT NULL DEFAULT 'view',
    subfolder TEXT NOT NULL DEFAULT '',
    is_owner INTEGER NOT NULL DEFAULT 0,
    deployed INTEGER NOT NULL DEFAULT 0,
    detached INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (folder_id, member_type, member_id),
    FOREIGN KEY (folder_id) REFERENCES shared_folders(id) ON DELETE CASCADE
);
"""

_FIELDS = "id, name, description, owner_type, owner_name, disk_dir, binned_name, binned_at"


class FolderNameTaken(Exception):
    pass


class SharedFolderManager(FolderMembers, BaseStore):
    """Shared folders. ``allows`` is the one answer to who may do what."""

    SCHEMA = FOLDERS_SCHEMA

    def __init__(self, db_path: Path, storage_dir: Path):
        super().__init__(db_path)
        self.storage_dir = storage_dir
        #: who exists (shared_folder_directory); without it nobody has access
        self.directory = None

    async def _post_init(self):
        await self._db.execute("PRAGMA foreign_keys = ON")
        await self._db.commit()
        # review 2, defect 7: a members table from before the detach record.
        # The guarded ALTER lives here as well as in shared_folder_upgrade so
        # the column-migration guard sees it in this file's _post_init; both
        # are idempotent (PRAGMA check), so whichever runs first wins.
        async with self._db.execute("PRAGMA table_info(folder_members)") as cursor:
            columns = {row[1] for row in await cursor.fetchall()}
        if "detached" not in columns:
            await self._db.execute(
                "ALTER TABLE folder_members ADD COLUMN detached INTEGER NOT NULL DEFAULT 0")
        await upgrade_schema(self._db, self._safe_label)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        for folder in await self._rows("binned_at IS NULL"):
            self._make_missing(folder)

    def attach(self, state) -> None:
        """Read people and agents from the running app's *state*."""
        self.directory = SharedFolderDirectory(state)

    async def bind(self) -> None:
        """Finish an update: owners for old folders, ids for old agent names.

        A failure leaves the rest for the next call and gives nobody anything.
        """
        if self.directory is None:
            return
        try:
            await bind_members(self, self.directory)
        except Exception:
            logger.exception("shared folder members could not be matched; will retry")

    @staticmethod
    def _safe_label(label: str) -> str:
        """Reduce a folder name or filename to a single flat, contained label.

        Names and filenames reach the filesystem from API callers, so a "..",
        a "/etc/..." absolute part, or an embedded "../" must never escape the
        shared-folder root (path traversal writing to cron, authorized_keys,
        etc.). A shared-folder name and an uploaded filename are both flat
        labels, so stripping to the basename is the correct, lossless guard.
        """
        # Normalize backslashes to forward slashes first: on POSIX, Path only
        # splits on "/", so a Windows-style "..\evil" would otherwise survive
        # as a literal name. Doing it here makes the guard platform-independent.
        safe = Path(str(label).replace("\\", "/")).name
        if not safe or safe in (".", "..") or "\x00" in safe:
            raise ValueError(f"invalid shared-folder name: {label!r}")
        return safe

    def _new_name(self, name: str) -> str:
        safe = self._safe_label(name)
        if safe.isdigit():  # a number in an address means a folder id
            raise ValueError(f"a shared-folder name cannot be only digits: {name!r}")
        return safe

    async def _rows(self, where: str = "1", args: tuple = ()) -> list[dict]:
        sql = f"SELECT {_FIELDS} FROM shared_folders WHERE {where} ORDER BY name"
        async with self._db.execute(sql, args) as cursor:
            keys = [column[0] for column in cursor.description]
            return [dict(zip(keys, row)) for row in await cursor.fetchall()]

    async def get(self, folder_id: int) -> dict | None:
        if not -2**63 <= folder_id < 2**63:  # more than the database can hold
            return None
        rows = await self._rows("id = ?", (folder_id,))
        return rows[0] if rows else None

    def folder_path(self, folder: dict) -> Path:
        """The folder on disk, found through its row and never through its name."""
        return self.storage_dir / folder["disk_dir"]

    def _make_missing(self, folder: dict) -> None:
        """A link whose drive is away is not missing: the folder works again when the drive is back."""
        if not os.path.lexists(self.folder_path(folder)):
            self.folder_path(folder).mkdir()

    async def allows(self, member: Member | None, folder_id: int, action: str,
                     path: str = "") -> bool:
        """May *member* do *action* at *path* in this folder?

        ``view`` reads anywhere in the folder. ``change`` writes into the
        directory *path*: anywhere, or only inside the member's one sub-folder.
        ``manage`` (members, name, removing) is for owners and admins, who are
        people. ``restore`` is ``manage`` for a folder in the bin; the other
        three apply only to a folder that is not.
        """
        if member is None or self.directory is None or not await self.directory.is_live(member):
            return False
        folder = await self.get(folder_id)
        if folder is None or (folder["binned_at"] is not None) != (action == "restore"):
            return False
        if action in ("manage", "restore"):
            if member.kind != "person":
                return False
            row = await self.member_row(folder_id, member.kind, member.id)
            return self.directory.is_admin(member) or bool(row and row["is_owner"])
        parts = split_path(path)
        if parts is None or action not in ("view", "change"):
            return False
        rows = await self.rights(folder_id, member)
        if action == "view":
            return bool(rows)
        return any(row["permission"] == "change"
                   and (inside := split_path(row["subfolder"])) is not None
                   and parts[:len(inside)] == inside for row in rows)

    async def find(self, member: Member | None, ref: str) -> dict | None:
        """The folder *ref* (a name, or an id) that *member* may view."""
        candidates = await self._rows("name = ? AND binned_at IS NULL", (ref,))
        if ref.isascii() and ref.isdigit() and len(ref) < 19:
            candidates += await self._rows("id = ?", (int(ref),))
        for folder in candidates:
            if await self.allows(member, folder["id"], "view"):
                return folder
        return None

    async def list_for(self, member: Member | None, action: str = "view") -> list[dict]:
        """Every folder on which *member* may do *action*."""
        listed = []
        for folder in await self._rows():
            if await self.allows(member, folder["id"], action):
                row = next(iter(await self.rights(folder["id"], member)), None)
                listed.append({
                    "id": folder["id"],
                    "name": folder["binned_name"] or folder["name"],
                    "description": folder["description"],
                    "owner_type": folder["owner_type"], "owner_name": folder["owner_name"],
                    "permission": row["permission"] if row else None,
                    "subfolder": row["subfolder"] if row else "",
                    "owner": bool(row and row["is_owner"]),
                    "binned_at": folder["binned_at"],
                })
        return listed

    async def create_folder(self, name: str, description: str = "",
                            owner_id: str | None = None,
                            agents: list[str] | None = None) -> int:
        """Create a folder owned by the person *owner_id*; *agents* are registry ids."""
        name = self._new_name(name)

        async def work():
            cursor = await self._db.execute(
                "INSERT INTO shared_folders (name, description, owner_type, owner_name, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (name, description, "user" if owner_id else "global", owner_id or "", time.time()))
            folder_id = cursor.lastrowid
            disk = name
            while os.path.lexists(self.storage_dir / disk) or await self._rows("disk_dir = ?", (disk,)):
                disk = f"share~{folder_id}~{secrets.token_hex(3)}"
            await self._db.execute(
                "UPDATE shared_folders SET disk_dir = ? WHERE id = ?", (disk, folder_id))
            if owner_id:
                await self.put_member(folder_id, "person", owner_id, "change", owner=True)
            for agent_id in agents or []:
                await self.put_member(folder_id, "agent", agent_id, "change")
            (self.storage_dir / disk).mkdir()
            return folder_id

        try:
            return await self._immediate_write(work, what="shared folder create")
        except sqlite3.IntegrityError as exc:
            raise FolderNameTaken(name) from exc

    async def rename(self, folder_id: int, name: str | None = None,
                     description: str | None = None) -> None:
        """Change the name or description. Members, id and files stay."""
        name = None if name is None else self._new_name(name)

        async def work():
            await self._db.execute(
                "UPDATE shared_folders SET name = COALESCE(?, name), "
                "description = COALESCE(?, description) WHERE id = ?",
                (name, description, folder_id))

        try:
            await self._immediate_write(work, what="shared folder rename")
        except sqlite3.IntegrityError as exc:
            raise FolderNameTaken(name) from exc

    async def delete_folder(self, folder_id: int) -> bool:
        """Put a folder into the bin. Files and members stay where they are, and nobody reaches them there:
        ``allows`` refuses everything but ``restore``."""
        async def work():
            # the name is free for others while the folder is in the bin
            cursor = await self._db.execute(
                "UPDATE shared_folders SET binned_name = name, name = '/bin/' || id, "
                "binned_at = ? WHERE id = ? AND binned_at IS NULL", (time.time(), folder_id))
            return cursor.rowcount > 0

        return await self._immediate_write(work, what="shared folder bin")

    async def restore(self, folder_id: int) -> str | None:
        """Bring a folder back from the bin; returns the name it has now."""
        async def work():
            folder = await self.get(folder_id)
            if folder is None:
                return None
            if folder["binned_at"] is None:  # restored while we were on our way
                return folder["name"]
            name, number = folder["binned_name"], 1
            while await self._rows("name = ?", (name,)):
                number += 1
                name = f"{folder['binned_name']}-{number}"
            self._make_missing(folder)
            await self._db.execute(
                "UPDATE shared_folders SET name = ?, binned_name = NULL, binned_at = NULL "
                "WHERE id = ?", (name, folder_id))
            return name

        return await self._immediate_write(work, what="shared folder restore")
