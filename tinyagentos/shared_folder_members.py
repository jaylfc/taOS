"""The member rows of shared folders. ``shared_folders.allows`` reads them."""
from __future__ import annotations

from tinyagentos.shared_folder_directory import Member
from tinyagentos.shared_folder_files import split_path


class LastOwner(Exception):
    """The change would leave a folder with no owner."""


class FolderMembers:
    """Mixed into SharedFolderManager."""

    async def member_row(self, folder_id: int, kind: str, member_id: str) -> dict | None:
        async with self._db.execute(
            "SELECT permission, subfolder, is_owner, deployed, detached FROM folder_members "
            "WHERE folder_id = ? AND member_type = ? AND member_id = ?",
            (folder_id, kind, member_id),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None or kind == "unknown":
            return None
        # a row made for an agent configured here ends when that agent is removed
        if row[3] and (self.directory is None or not self.directory.is_configured(member_id)):
            return None
        return {"permission": row[0], "subfolder": row[1], "is_owner": bool(row[2]),
                "detached": bool(row[4])}

    async def rights(self, folder_id: int, member: Member) -> list[dict]:
        """The rows that count for *member*, the strongest first.

        An agent has its own row. A person has their own, and what their agents
        set up on this computer have. Being an owner is never passed on.
        """
        own = await self.member_row(folder_id, member.kind, member.id)
        found = [own] if own else []
        if member.kind == "person" and self.directory is not None:
            for each in await self.members(folder_id):
                agent = each["member_id"]
                if (each["member_type"] != "agent" or not self.directory.is_configured(agent)
                        or await self.directory.person_of(agent) != member.id
                        or not await self.directory.agent_is_live(agent)):
                    continue
                row = await self.member_row(folder_id, "agent", agent)
                if row:
                    found.append({**row, "is_owner": False})
        return sorted(found, key=lambda r: (not r["is_owner"], r["permission"] != "change",
                                            bool(r["subfolder"])))

    async def members(self, folder_id: int) -> list[dict]:
        async with self._db.execute(
            "SELECT member_type, member_id, permission, subfolder, is_owner, detached "
            "FROM folder_members "
            "WHERE folder_id = ? ORDER BY is_owner DESC, member_type, member_id", (folder_id,),
        ) as cursor:
            return [{"member_type": r[0], "member_id": r[1], "permission": r[2],
                     "subfolder": r[3], "owner": bool(r[4]), "detached": bool(r[5])}
                    for r in await cursor.fetchall()]

    async def put_member(self, folder_id: int, kind: str, member_id: str, permission: str,
                         subfolder: str = "", owner: bool = False) -> None:
        """Write one row, inside the caller's transaction.

        ``detached`` is the owner's own decision to keep the folder out of this
        member's container (review 2, defect 7); a permission change never
        touches it, so INSERT OR REPLACE writes back what the row has.
        """
        deployed = (kind == "agent" and self.directory is not None
                    and self.directory.is_configured(member_id))
        async with self._db.execute(
            "SELECT detached FROM folder_members "
            "WHERE folder_id = ? AND member_type = ? AND member_id = ?",
            (folder_id, kind, member_id),
        ) as cursor:
            current = await cursor.fetchone()
        detached = current[0] if current is not None else 0
        await self._db.execute(
            "INSERT OR REPLACE INTO folder_members "
            "(folder_id, member_type, member_id, permission, subfolder, is_owner, deployed, "
            "detached) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (folder_id, kind, member_id, permission, subfolder, int(owner), int(deployed),
             detached))

    async def set_detached(self, folder_id: int, kind: str, member_id: str,
                           detached: bool) -> None:
        """Record that the owner took the folder out of this member's container
        (detach sets it, attach clears it). The reconcile never brings the
        device back while it stands."""

        async def work():
            await self._db.execute(
                "UPDATE folder_members SET detached = ? "
                "WHERE folder_id = ? AND member_type = ? AND member_id = ?",
                (int(detached), folder_id, kind, member_id))

        await self._immediate_write(work, what="shared folder member detached")

    async def _keep_an_owner(self, folder_id: int, kind: str, member_id: str) -> None:
        owners = [m for m in await self.members(folder_id) if m["owner"]]
        if not any(m["member_type"] == kind and m["member_id"] == member_id for m in owners):
            return
        if not any(m["member_id"] != member_id and self.directory is not None
                   and self.directory.person_is_live(m["member_id"]) for m in owners):
            raise LastOwner()

    async def set_member(self, folder_id: int, kind: str, member_id: str, permission: str,
                         subfolder: str = "", owner: bool | None = None) -> None:
        """Add or change a member. ``owner`` None keeps what the member is."""
        parts = split_path(subfolder)
        if permission not in ("view", "change"):
            raise ValueError("permission is 'view' or 'change'")
        if parts is None or (parts and permission != "change"):
            raise ValueError("a sub-folder is a path inside the folder, for 'change'")

        async def work():
            current = await self.member_row(folder_id, kind, member_id)
            owns = bool(current and current["is_owner"]) if owner is None else owner
            if owns and (kind != "person" or permission != "change" or parts):
                if owner is None:
                    owns = False
                else:
                    raise ValueError("an owner is a person who may change the whole folder")
            if not owns:
                await self._keep_an_owner(folder_id, kind, member_id)
            await self.put_member(folder_id, kind, member_id, permission, "/".join(parts), owns)

        await self._immediate_write(work, what="shared folder member")

    async def remove_member(self, folder_id: int, kind: str, member_id: str) -> bool:
        async def work():
            await self._keep_an_owner(folder_id, kind, member_id)
            cursor = await self._db.execute(
                "DELETE FROM folder_members WHERE folder_id = ? AND member_type = ? "
                "AND member_id = ?", (folder_id, kind, member_id))
            return cursor.rowcount > 0

        return await self._immediate_write(work, what="shared folder member removal")

    async def set_owner(self, folder_id: int, user_id: str) -> None:
        """Make *user_id* the one owner; the owners before have no part in it any more."""
        async def work():
            await self._db.execute(
                "DELETE FROM folder_members WHERE folder_id = ? AND is_owner = 1", (folder_id,))
            await self.put_member(folder_id, "person", user_id, "change", owner=True)
            await self._db.execute(
                "UPDATE shared_folders SET owner_type = 'user', owner_name = ? WHERE id = ?",
                (user_id, folder_id))

        await self._immediate_write(work, what="shared folder owner")
