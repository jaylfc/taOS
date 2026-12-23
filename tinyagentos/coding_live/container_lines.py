"""The part of the live list store that serves recorded containers: their
credential lines, the worker's single-use requests, and ending them."""
from __future__ import annotations

import secrets
import uuid


MAX_CONTAINERS_PER_USER = 50
# A container's credential is replaced after RENEW_S and dead after LIFE_S, so
# that a copy of the container or of its file does not last.
RENEW_S = 20 * 3600
LIFE_S = 24 * 3600


class ContainerLines:
    """Mixed into ``CodingLiveStore``, which holds the database and gives
    ``_now()``, ``_digest()`` and ``_prefix``."""

    async def container_line(self, container_id: str) -> dict | None:
        async with self._tx_lock:
            return await self._collector(
                "container_id = ? AND revoked_at IS NULL", (container_id,))

    def new_credential(self) -> str:
        return self._prefix + secrets.token_urlsafe(32)

    async def issue_container(
        self, owner: str, container_id: str, *, worker: str, key_fp: str, container: str,
        credential: str, file_sha: str, pin: str, allowed,
    ) -> str:
        """Put *credential* in the place of the container's line, in one write.
        ``allowed()`` is asked inside it, so that a Remove lands wholly before
        or after. Returns "issued", "withdrawn" or "full"."""
        async def work():
            if not await allowed():
                return "withdrawn"
            held = await self._all(
                "SELECT user_id, collector_id, container_id FROM coding_live_collectors "
                "WHERE container_id != '' AND revoked_at IS NULL")
            others = [r for r in held if r[0] == owner and r[2] != container_id]
            if len(others) >= MAX_CONTAINERS_PER_USER:
                return "full"
            for user_id, collector_id, of in [tuple(r) for r in held]:
                if of == container_id:
                    await self._revoke_in_write(user_id, collector_id)
            now = self._now()
            await self._db.execute(
                "INSERT INTO coding_live_collectors "
                "(collector_id, user_id, machine, token_hash, created_at, approved_at, "
                "container_id, worker, key_fp, container, file_sha, pin, issued_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                # ":" is not allowed in a name a person gives, so never a clash.
                (uuid.uuid4().hex, owner, f":{container_id}", self._digest(credential), now, now,
                 container_id, worker, key_fp, container, file_sha, pin, now))
            return "issued"

        return await self._write(work, what="issue container collector")

    async def renew(self, collector_id: str, credential: str, file_sha: str, pin: str,
                    *, held: str, allowed) -> str:
        """A new credential on the same line, in one write. The one before works
        until the new one is used. *held* is the digest of the worker's file:
        when it is not the current one, the last renewal never arrived and the
        credential before that stays."""
        async def work():
            if not await allowed():
                return "withdrawn"
            cur = await self._db.execute(
                "UPDATE coding_live_collectors SET "
                "prev_token_hash = CASE WHEN file_sha != ? AND prev_token_hash != '' "
                "THEN prev_token_hash ELSE token_hash END, "
                "prev_issued_at = CASE WHEN file_sha != ? AND prev_token_hash != '' "
                "THEN prev_issued_at ELSE issued_at END, "
                "prev_file_sha = CASE WHEN file_sha != ? AND prev_token_hash != '' "
                "THEN prev_file_sha ELSE file_sha END, "
                "token_hash = ?, issued_at = ?, file_sha = ?, pin = ? "
                "WHERE collector_id = ? AND revoked_at IS NULL",
                (held, held, held, self._digest(credential), self._now(), file_sha, pin, collector_id))
            return "issued" if cur.rowcount else "withdrawn"

        return await self._write(work, what="renew container collector")

    async def container_of(self, user_id: str, collector_id: str) -> str:
        """The container this line, live or replaced since, was for."""
        rows = await self._read(
            "SELECT container_id FROM coding_live_collectors "
            "WHERE user_id = ? AND collector_id = ?", (user_id, collector_id))
        return rows[0][0] if rows else ""

    async def last_heard(self, container_id: str) -> float | None:
        """When a container last sent a list, under any of its credentials."""
        rows = await self._read(
            "SELECT MAX(last_sync_at) FROM coding_live_collectors WHERE container_id = ?",
            (container_id,))
        return rows[0][0]

    async def use_nonce(self, worker: str, nonce: str) -> bool:
        """False when this worker's request was seen in the last ten minutes."""
        async def work():
            now = self._now()
            await self._db.execute("DELETE FROM coding_live_nonces WHERE seen_at < ?", (now - 600,))
            cur = await self._db.execute(
                "INSERT OR IGNORE INTO coding_live_nonces (worker, nonce, seen_at) "
                "VALUES (?, ?, ?)", (worker, nonce, now))
            return cur.rowcount == 1

        return await self._write(work, what="note worker nonce")

    async def asked_lately(self, worker: str) -> bool:
        """Whether this worker has asked for anything in the last ten minutes."""
        return bool(await self._read(
            "SELECT 1 FROM coding_live_nonces WHERE worker = ? AND seen_at >= ? LIMIT 1",
            (worker, self._now() - 600)))

    async def end_where(self, column: str, value: str) -> list[str]:
        """Revoke the live lines of one worker or container, in one write;
        returns their owners."""
        assert column in ("worker", "container_id") and value

        async def work():
            rows = await self._all(
                f"SELECT user_id, collector_id FROM coding_live_collectors "
                f"WHERE {column} = ? AND revoked_at IS NULL", (value,))
            for user_id, collector_id in [tuple(r) for r in rows]:
                await self._revoke_in_write(user_id, collector_id)
            return sorted({r[0] for r in rows})

        return await self._write(work, what="end collectors")
