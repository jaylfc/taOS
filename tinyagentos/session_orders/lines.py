"""The credential of each place, and what it may still do with it.

A line is ``open`` (everything) or ``ending`` (End orders only). It goes when
nothing of its owner runs there any more, or at once when the machine is not
the recorded one. The hash of a credential whose line went is kept: only that
credential is told so. One we do not know, after an older database was put
back for example, must not make a place end anything.
"""
from __future__ import annotations

import asyncio
import hashlib
import secrets
import time

PREFIX = "taosplc_"
MAX_PLACES_PER_USER = 50
# Replaced after RENEW_S. After LIFE_S it only fetches End orders, so that a
# copy of the container is given no starts.
RENEW_S = 20 * 3600
LIFE_S = 24 * 3600

_COLS = ("place_id", "user_id", "worker", "key_fp", "token_hash", "prev_token_hash", "file_sha", "prev_file_sha",
         "pin", "issued_at", "prev_issued_at", "state")
_LINE = ", ".join(_COLS)
# What may still run. One that was never fetched does not.
OPEN = "state NOT IN ('failed', 'ended', 'waiting')"
_clock = time.time  # replaced in tests


def _digest(credential: str) -> str:
    return hashlib.sha256(credential.encode()).hexdigest()


def new_credential() -> str:
    return PREFIX + secrets.token_urlsafe(32)


class PlaceLines:
    """Mixed into ``SessionOrderStore``, which gives ``_write``, ``_rows``,
    ``_read`` and ``_wish``."""

    # -- a poll that waits -----------------------------------------------------

    def bell(self, place_id: str) -> asyncio.Event:
        """Rings when there may be something new for this place."""
        event = asyncio.Event()
        self._bells.setdefault(place_id, set()).add(event)
        return event

    def put_away(self, place_id: str, event: asyncio.Event) -> None:
        self._bells.get(place_id, set()).discard(event)
        if not self._bells.get(place_id):
            self._bells.pop(place_id, None)

    def ring(self, place_id: str) -> None:
        for event in self._bells.get(place_id, ()):
            event.set()

    # -- reading ---------------------------------------------------------------

    async def _line_of(self, place_id: str) -> dict | None:
        rows = await self._rows(f"SELECT {_LINE} FROM session_place_keys WHERE place_id = ?", (place_id,))
        return dict(zip(_COLS, rows[0])) if rows else None

    async def line(self, place_id: str) -> dict | None:
        async with self._tx_lock:
            return await self._line_of(place_id)

    async def lines(self, *, worker: str | None = None, user_id: str | None = None) -> list[dict]:
        return [dict(zip(_COLS, r)) for r in await self._read(
            f"SELECT {_LINE} FROM session_place_keys WHERE (?1 IS NULL OR worker = ?1) AND (?2 IS NULL OR user_id = ?2) "
            "ORDER BY place_id", (worker, user_id))]

    async def by_credential(self, credential: str) -> dict | str:
        """The line, with ``stale`` when the credential is too old for starts;
        or "gone" when its line was dropped, or "unknown"."""
        held = _digest(credential)
        async with self._tx_lock:  # both looked at together: it may be dropped now
            rows = await self._rows(f"SELECT {_LINE} FROM session_place_keys WHERE token_hash = ?1 OR prev_token_hash = ?1", (held,))
            if not rows:
                return "gone" if await self._rows("SELECT 1 FROM session_place_gone WHERE token_hash = ?", (held,)) else "unknown"
        line = dict(zip(_COLS, rows[0]))
        newest = line["token_hash"] == held
        if newest and line["prev_token_hash"]:  # the new one has arrived

            async def work():
                await self._db.execute("UPDATE session_place_keys SET prev_token_hash = '', prev_file_sha = '' "
                                       "WHERE place_id = ? AND token_hash = ?", (line["place_id"], held))
            await self._write(work, what="retire a place's old credential")
        line["stale"] = _clock() - line["issued_at" if newest else "prev_issued_at"] > LIFE_S
        return line

    # -- giving out --------------------------------------------------------------

    async def issue_place(self, place_id: str, user_id: str, *, worker: str, key_fp: str, credential: str, file_sha: str,
                          pin: str, allowed) -> str:
        """A new line. ``allowed(devices)`` is asked inside the write, with the
        devices on which this person ticked the place. Returns "issued",
        "withdrawn" or "full"."""
        async def work():
            if not await allowed(await self._ticks(place_id, user_id)):
                return "withdrawn"
            others = await self._rows("SELECT COUNT(*) FROM session_place_keys WHERE user_id = ? AND place_id != ?", (user_id, place_id))
            if others[0][0] >= MAX_PLACES_PER_USER:
                return "full"
            old = await self._line_of(place_id)
            if old is not None and (old["user_id"], old["key_fp"]) != (user_id, key_fp):
                await self._drop(old)
            await self._db.execute(
                "INSERT OR REPLACE INTO session_place_keys (place_id, user_id, worker, key_fp, token_hash, file_sha, pin, issued_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (place_id, user_id, worker, key_fp, _digest(credential), file_sha, pin, _clock()))
            return "issued"
        return await self._write(work, what="issue a place's credential")

    async def renew_place(self, place_id: str, *, credential: str, file_sha: str, pin: str, held: str, allowed) -> str:
        """A new credential on the same line, whatever state that is in: its Ends
        have to arrive. The one before works until the new one is used. *held*
        is the checksum of the file that is there now."""
        async def work():
            line = await self._line_of(place_id)
            if line is None or not held or held not in (line["file_sha"], line["prev_file_sha"]) \
                    or not await allowed(line, await self._last(line)):
                return "withdrawn"
            # The last renewal never arrived: the credential before it stays.
            keep = held != line["file_sha"]
            await self._db.execute(
                "UPDATE session_place_keys SET prev_token_hash = ?, prev_file_sha = ?, prev_issued_at = ?, "
                "token_hash = ?, file_sha = ?, pin = ?, issued_at = ? WHERE place_id = ?",
                (*((line["prev_token_hash"], line["prev_file_sha"], line["prev_issued_at"]) if keep
                   else (line["token_hash"], line["file_sha"], line["issued_at"])),
                 _digest(credential), file_sha, pin, _clock(), place_id))
            return "issued"
        return await self._write(work, what="renew a place's credential")

    # -- what a line may do --------------------------------------------------------

    async def _ticks(self, place_id: str, user_id: str) -> set[str]:
        return {r[0] for r in await self._rows(
            "SELECT device_id FROM session_start_places WHERE place_id = ? AND user_id = ?", (place_id, user_id))}

    async def _last(self, line: dict) -> bool:
        """The last End all of a removed person is waiting."""
        return bool(await self._rows("SELECT 1 FROM session_ends WHERE user_id = ? AND place_id = ? AND last = 1",
                                     (line["user_id"], line["place_id"])))

    async def _drop(self, line: dict) -> None:
        for held in (line["token_hash"], line["prev_token_hash"]):
            if held:
                await self._db.execute("INSERT OR REPLACE INTO session_place_gone (token_hash, gone_at) VALUES (?, ?)", (held, _clock()))
        await self._db.execute("DELETE FROM session_place_keys WHERE place_id = ?", (line["place_id"],))
        await self._refuse_waiting(line)
        self.ring(line["place_id"])

    async def _refuse_waiting(self, line: dict) -> None:
        await self._db.execute(
            "UPDATE session_starts SET state = 'failed', error = 'the right was taken away', changed_at = ? "
            "WHERE user_id = ? AND place_id = ? AND state = 'waiting'", (_clock(), line["user_id"], line["place_id"]))

    async def _drop_if_over(self, user_id: str, place_id: str) -> bool:
        """An ending line goes in the same write as the last thing it waited for."""
        line = await self._line_of(place_id)
        if line is None or line["user_id"] != user_id or line["state"] != "ending":
            return False
        if await self._rows(f"SELECT 1 FROM session_starts WHERE user_id = ?1 AND place_id = ?2 AND {OPEN} "
                            "UNION ALL SELECT 1 FROM session_ends WHERE user_id = ?1 AND place_id = ?2 LIMIT 1", (user_id, place_id)):
            return False
        await self._drop(line)
        return True

    async def _is_ending(self, user_id: str, place_id: str) -> bool:
        line = await self._line_of(place_id)
        return line is not None and (line["user_id"], line["state"]) == (user_id, "ending")

    async def _begin_ending(self, line: dict, *, everything: bool) -> None:
        user_id, place_id = line["user_id"], line["place_id"]
        await self._db.execute("UPDATE session_place_keys SET state = 'ending' WHERE place_id = ?", (place_id,))
        await self._refuse_waiting(line)
        if everything:
            await self._wish(user_id, place_id, "")
        elif not await self._rows("SELECT 1 FROM session_ends WHERE user_id = ? AND place_id = ? AND run_id = ''", (user_id, place_id)):
            for (run_id,) in await self._rows(
                    f"SELECT id FROM session_starts WHERE user_id = ? AND place_id = ? AND risky = 1 AND {OPEN}", (user_id, place_id)):
                await self._wish(user_id, place_id, run_id)
        self.ring(place_id)

    async def settle(self, place_id: str, standing) -> str:
        """Bring the line in step with what is so now. ``standing(line, devices,
        last)`` says "dropped", "removed", "held", "ending" or "open". Returns "none",
        "dropped", "held", "ending" or "open".

        Ends are asked only where open turns into ending: asked again they would
        be sent again, and the line would never go."""
        async def work():
            line = await self._line_of(place_id)
            if line is None:
                return "none"
            user_id = line["user_id"]
            now = await standing(line, await self._ticks(place_id, user_id), await self._last(line))
            if now == "dropped":
                await self._drop(line)
                return "dropped"
            if now == "held":
                return "held"
            if now == "open":
                if line["state"] != "open":
                    await self._db.execute("UPDATE session_place_keys SET state = 'open' WHERE place_id = ?", (place_id,))
                return "open"
            if line["state"] == "open":
                await self._begin_ending(line, everything=now == "removed")
            return "dropped" if await self._drop_if_over(user_id, place_id) else "ending"
        return await self._write(work, what="settle a place")

    async def switch_off(self, place_id: str, confirmed: int, flag) -> int | None:
        """``flag()`` switches the list of this machine off, if no more sessions
        without checks run there than the person was told. Else how many do.
        In one write, so that none is handed out in between."""
        async def work():
            count = (await self._rows(f"SELECT COUNT(*) FROM session_starts WHERE place_id = ? AND risky = 1 AND {OPEN}", (place_id,)))[0][0]
            if count > confirmed:
                return count
            await flag()
            line = await self._line_of(place_id)
            if line is not None and line["state"] == "open":
                await self._begin_ending(line, everything=False)
                await self._drop_if_over(line["user_id"], place_id)
            return None
        return await self._write(work, what="switch a machine's list off")

    async def reached(self, user_id: str) -> set[str]:
        """The places of this person that an End can be meant for: with a line,
        or with something that may still run."""
        return {r[0] for r in await self._read(
            f"SELECT place_id FROM session_place_keys WHERE user_id = ?1 UNION SELECT place_id FROM session_starts WHERE user_id = ?1 AND {OPEN}",
            (user_id,))}
