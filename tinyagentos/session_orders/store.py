"""Who may start sessions where, what was started, and what is to be ended.

A start is written here before anybody hears of it, once per request of a
device, and the row stays: it is the owner's log, which no device can change.
Chosen folders are not kept. What a place answered is its claim. A place can get
another owner, so whatever comes from it counts only for the rows of its owner.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid

from tinyagentos.base_store import BaseStore
from tinyagentos.session_orders.lines import OPEN, PlaceLines

STARTS_PER_HOUR = 10
WAITING_S = 60  # an order nobody fetched by then is not carried out any more
ANSWER_S = 120
_SETTLE_S = 60  # so old an answer must be before a missing session counts as ended
OVER = ("failed", "ended")
# Why a place ended a session by itself, as the owner reads it.
ENDED_BECAUSE = {
    "refused": "ended at the machine: taOS had refused it for ten minutes",
    "other-owner": "ended at the machine: it belongs to another place or person now",
    "unused": "ended at the machine: it ran without checks and nobody used it",
    "services": "ended when the computer restarted this person's services",
    "machine": "ended when the computer restarted",
}
_clock = time.time  # replaced in tests

_COLS = ("id", "device_id", "device_name", "user_id", "place_id", "place_name", "tool", "mode", "risky",
         "state", "error", "pid", "made_at", "changed_at", "others_may_run")
_ROW = ", ".join(_COLS)


def _start(row) -> dict:
    out = dict(zip(_COLS, row))
    out["risky"], out["others_may_run"] = bool(out["risky"]), bool(out["others_may_run"])
    # Worked out when read, so that a restart of the controller changes nothing.
    age = _clock() - out["changed_at"]
    if out["state"] == "waiting" and age > WAITING_S:
        out.update(state="failed", error="the machine did not fetch it")
    elif out["state"] == "handed" and age > ANSWER_S:
        out["state"] = "unknown"
    return out


class SessionOrderStore(PlaceLines, BaseStore):
    AUTOCOMMIT = True  # every write goes through _immediate_write
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS session_start_places (
        device_id TEXT NOT NULL,
        place_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        PRIMARY KEY (device_id, place_id)
    );
    CREATE TABLE IF NOT EXISTS session_starts (
        id TEXT PRIMARY KEY,
        request_key TEXT NOT NULL,
        device_id TEXT NOT NULL,
        device_name TEXT NOT NULL,
        user_id TEXT NOT NULL,
        place_id TEXT NOT NULL,
        place_name TEXT NOT NULL,
        tool TEXT NOT NULL,
        mode TEXT NOT NULL,
        risky INTEGER NOT NULL,
        state TEXT NOT NULL,
        error TEXT NOT NULL DEFAULT '',
        pid INTEGER,
        made_at REAL NOT NULL,
        changed_at REAL NOT NULL,
        others_may_run INTEGER NOT NULL DEFAULT 0,
        UNIQUE (device_id, request_key)
    );
    CREATE INDEX IF NOT EXISTS idx_session_starts_user ON session_starts(user_id, made_at);
    CREATE INDEX IF NOT EXISTS idx_session_starts_place ON session_starts(place_id, state);
    CREATE TABLE IF NOT EXISTS session_ends (
        place_id TEXT NOT NULL,
        run_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        order_id TEXT NOT NULL DEFAULT '',
        sent_at REAL NOT NULL DEFAULT 0,
        said TEXT NOT NULL DEFAULT '',
        last INTEGER NOT NULL DEFAULT 0,
        asked_at REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, place_id, run_id)
    );
    CREATE TABLE IF NOT EXISTS session_people_leaving (
        user_id TEXT PRIMARY KEY,
        places TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS session_place_keys (
        place_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        worker TEXT NOT NULL,
        key_fp TEXT NOT NULL,
        token_hash TEXT NOT NULL,
        prev_token_hash TEXT NOT NULL DEFAULT '',
        file_sha TEXT NOT NULL,
        prev_file_sha TEXT NOT NULL DEFAULT '',
        pin TEXT NOT NULL,
        issued_at REAL NOT NULL,
        prev_issued_at REAL NOT NULL DEFAULT 0,
        state TEXT NOT NULL DEFAULT 'open'
    );
    CREATE TABLE IF NOT EXISTS session_place_gone (
        token_hash TEXT PRIMARY KEY,
        gone_at REAL NOT NULL
    );
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bells: dict[str, set[asyncio.Event]] = {}

    async def _write(self, work, *, what: str):
        # Runs to its end also when the caller is cancelled.
        task = asyncio.ensure_future(self._immediate_write(work, what=what))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        return await asyncio.shield(task)

    async def _rows(self, sql: str, params: tuple = ()) -> list:
        async with await self._db.execute(sql, params) as cur:
            return list(await cur.fetchall())

    async def _read(self, sql: str, params: tuple = ()) -> list:
        async with self._tx_lock:
            return await self._rows(sql, params)

    # -- where a device may start --------------------------------------------

    async def places_of(self, device_id: str) -> set[str]:
        return {r[0] for r in await self._read(
            "SELECT place_id FROM session_start_places WHERE device_id = ?", (device_id,))}

    async def ticked_on(self, place_id: str, user_id: str) -> set[str]:
        async with self._tx_lock:
            return await self._ticks(place_id, user_id)

    async def set_places(self, device_id: str, user_id: str, place_ids: set[str]) -> None:
        async def work():
            for run_id, place_id in await self._rows(
                    "SELECT id, place_id FROM session_starts WHERE device_id = ? AND user_id = ? AND risky = 1 "
                    "AND state NOT IN ('failed', 'ended')", (device_id, user_id)):
                if place_id not in place_ids:  # it could not end them itself any more
                    await self._ask_end(user_id, place_id, run_id)
            await self._db.execute("DELETE FROM session_start_places WHERE device_id = ?", (device_id,))
            await self._db.executemany(
                "INSERT INTO session_start_places (device_id, place_id, user_id) VALUES (?, ?, ?)",
                [(device_id, p, user_id) for p in sorted(place_ids)])
        await self._write(work, what="set session places")

    async def devices_of(self, user_id: str) -> set[str]:
        return {r[0] for r in await self._read(
            "SELECT DISTINCT device_id FROM session_start_places WHERE user_id = ?", (user_id,))}

    # -- starts --------------------------------------------------------------

    async def find(self, device_id: str, request_key: str) -> dict | None:
        rows = await self._read(f"SELECT {_ROW} FROM session_starts WHERE device_id = ? AND request_key = ?",
                                (device_id, request_key))
        return _start(rows[0]) if rows else None

    async def get(self, start_id: str) -> dict | None:
        rows = await self._read(f"SELECT {_ROW} FROM session_starts WHERE id = ?", (start_id,))
        return _start(rows[0]) if rows else None

    async def room(self, user_id: str) -> bool:
        rows = await self._read("SELECT COUNT(*) FROM session_starts WHERE user_id = ? AND made_at > ?",
                                (user_id, _clock() - 3600))
        return rows[0][0] < STARTS_PER_HOUR

    async def claim(self, *, request_key: str, device_id: str, device_name: str, user_id: str, place_id: str,
                    place_name: str, tool: str, mode: str, risky: bool) -> dict | None:
        """The new start, or None when the hour is full. A request key that was
        used before raises, so nothing can be started twice by it."""
        start_id, now = uuid.uuid4().hex, _clock()

        async def work():
            got = await self._rows("SELECT COUNT(*) FROM session_starts WHERE user_id = ? AND made_at > ?",
                                   (user_id, now - 3600))
            if got[0][0] >= STARTS_PER_HOUR:
                return False
            await self._db.execute(
                "INSERT INTO session_starts (id, request_key, device_id, device_name, user_id, place_id, place_name, "
                "tool, mode, risky, state, made_at, changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'waiting', ?, ?)",
                (start_id, request_key, device_id, device_name, user_id, place_id, place_name, tool, mode, int(risky), now, now))
            return True

        return await self.get(start_id) if await self._write(work, what="claim session start") else None

    async def hand_out(self, start_id: str) -> bool:
        """True once: from then on this start is never given to anybody again."""
        async def work():
            cur = await self._db.execute(
                "UPDATE session_starts SET state = 'handed', changed_at = ? WHERE id = ? AND state = 'waiting' AND changed_at >= ?",
                (_clock(), start_id, _clock() - WAITING_S))
            return cur.rowcount == 1
        return await self._write(work, what="hand out session start")

    async def answered(self, start_id: str, user_id: str, place_id: str, state: str, error: str = "", pid: int | None = None) -> bool:
        async def work():
            cur = await self._db.execute(
                "UPDATE session_starts SET state = ?, error = ?, pid = ?, changed_at = ? "
                "WHERE id = ? AND user_id = ? AND place_id = ? AND state = 'handed'",
                (state, error, pid, _clock(), start_id, user_id, place_id))
            await self._drop_if_over(user_id, place_id)
            return cur.rowcount == 1
        return await self._write(work, what="answer session start")

    async def refuse_waiting(self, start_id: str, error: str) -> None:
        async def work():
            await self._db.execute(
                "UPDATE session_starts SET state = 'failed', error = ?, changed_at = ? WHERE id = ? AND state = 'waiting'",
                (error, _clock(), start_id))
        await self._write(work, what="refuse session start")

    async def running(self, user_id: str, place_id: str, ids: set[str]) -> None:
        """What the place says is running. The rest has ended, a late one has come,
        and one that was called over and still runs is there again."""
        async def work():
            now = _clock()
            rows = await self._rows(
                "SELECT id, state, changed_at, risky, device_id FROM session_starts WHERE user_id = ? AND place_id = ? AND "
                "(state IN ('handed', 'started', 'at-computer', 'unknown') OR id IN (SELECT value FROM json_each(?)))",
                (user_id, place_id, json.dumps(sorted(ids))))
            for start_id, state, changed, risky, device_id in rows:
                late = state == "unknown" or (state == "handed" and now - changed > ANSWER_S)
                if state in (*OVER, "waiting"):
                    if state == "waiting" or now - changed <= _SETTLE_S:  # it may have been listed just before
                        continue
                    new = "started"
                    if risky and (await self._is_ending(user_id, place_id) or not await self._rows(
                            "SELECT 1 FROM session_start_places WHERE device_id = ? AND place_id = ?", (device_id, place_id))):
                        await self._ask_end(user_id, place_id, start_id)  # what allowed it went away meanwhile
                elif start_id in ids and late:
                    new = "started"
                elif start_id not in ids and state != "handed" and now - changed > _SETTLE_S:
                    new = "ended"
                elif start_id not in ids and late and now - changed > 10 * ANSWER_S:
                    new = "ended"
                else:
                    continue
                await self._db.execute(
                    "UPDATE session_starts SET state = ?, error = CASE WHEN state IN ('failed', 'ended') THEN '' ELSE error END, "
                    "changed_at = ? WHERE id = ?", (new, now, start_id))
                if new == "ended":
                    await self._db.execute("DELETE FROM session_ends WHERE user_id = ? AND place_id = ? AND run_id = ?",
                                           (user_id, place_id, start_id))
            await self._drop_if_over(user_id, place_id)
        await self._write(work, what="note running sessions")

    async def ended_there(self, user_id: str, place_id: str, why: dict[str, str]) -> None:
        """What the place ended without an order, and its reason. Only for the rows
        of this owner: others may have been there before."""
        async def work():
            for start_id, reason in why.items():
                if reason not in ENDED_BECAUSE:
                    continue
                await self._db.execute(
                    "UPDATE session_starts SET state = 'ended', error = ?, changed_at = ? WHERE id = ? AND user_id = ? AND place_id = ? "
                    "AND state NOT IN ('waiting', 'failed') AND NOT (state = 'ended' AND error != '')",
                    (ENDED_BECAUSE[reason], _clock(), start_id, user_id, place_id))
                await self._db.execute("DELETE FROM session_ends WHERE user_id = ? AND place_id = ? AND run_id = ? AND EXISTS "
                                       "(SELECT 1 FROM session_starts WHERE id = run_id AND state = 'ended')", (user_id, place_id, start_id))
            await self._drop_if_over(user_id, place_id)
        await self._write(work, what="note what a place ended")

    async def list_starts(self, user_id: str, limit: int = 100) -> list[dict]:
        """The newest, and every one that may still run however old it is."""
        rows = await self._read(
            f"SELECT {_ROW} FROM session_starts WHERE user_id = ?1 AND (state IN ('handed', 'started', 'at-computer', 'unknown') "
            "OR id IN (SELECT id FROM session_starts WHERE user_id = ?1 ORDER BY made_at DESC, id LIMIT ?2)) "
            "ORDER BY made_at DESC, id", (user_id, limit))
        ends = {(p, r): said for p, r, said in await self._read(
            "SELECT place_id, run_id, said FROM session_ends WHERE user_id = ?", (user_id,))}
        out = []
        for row in rows:
            start = _start(row)
            for key in ((start["place_id"], start["id"]), (start["place_id"], "")):
                if key in ends and start["state"] not in OVER:
                    start["ending"] = ends[key] or "asked"
            out.append(start)
        return out

    # -- ending --------------------------------------------------------------

    async def ask_end(self, user_id: str, place_id: str, run_id: str = "") -> None:
        """A wish that stays until the place confirms it. "" ends all of them."""
        async def work():
            await self._ask_end(user_id, place_id, run_id)
        await self._write(work, what="ask to end a session")

    async def _ask_end(self, user_id: str, place_id: str, run_id: str) -> None:
        await self._db.execute(
            "INSERT INTO session_ends (place_id, run_id, user_id, asked_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (user_id, place_id, run_id) DO UPDATE SET sent_at = 0", (place_id, run_id, user_id, _clock()))
        await self._db.execute(
            "UPDATE session_starts SET state = 'failed', error = 'stopped before it started', changed_at = ? "
            "WHERE user_id = ? AND place_id = ? AND state = 'waiting' AND (? = '' OR id = ?)",
            (_clock(), user_id, place_id, run_id, run_id))
        self.ring(place_id)

    async def _wish(self, user_id: str, place_id: str, run_id: str) -> None:
        """Ask, unless that was asked already."""
        if not await self._rows("SELECT 1 FROM session_ends WHERE user_id = ? AND place_id = ? AND run_id = ?", (user_id, place_id, run_id)):
            await self._ask_end(user_id, place_id, run_id)

    async def next_end(self, user_id: str, place_id: str, again_after_s: float) -> dict | None:
        """The wish to send now, with a new order id."""
        order_id, now = uuid.uuid4().hex, _clock()

        async def work():
            rows = await self._rows(
                "SELECT run_id FROM session_ends WHERE user_id = ? AND place_id = ? AND (sent_at <= ? OR sent_at > ?) "
                "ORDER BY run_id LIMIT 1", (user_id, place_id, now - again_after_s, now))
            if not rows:
                return None
            await self._db.execute(
                "UPDATE session_ends SET order_id = ?, sent_at = ? WHERE user_id = ? AND place_id = ? AND run_id = ?",
                (order_id, now, user_id, place_id, rows[0][0]))
            return {"id": order_id, "run": rows[0][0]}
        return await self._write(work, what="send an end")

    async def ending_all(self, user_id: str, place_id: str) -> bool:
        return bool(await self._read(
            "SELECT 1 FROM session_ends WHERE user_id = ? AND place_id = ? AND run_id = ''", (user_id, place_id)))

    async def end_answered(self, user_id: str, place_id: str, order_id: str, said: str, others: bool) -> bool:
        """``said``: ended, not-ours (it ended long ago), still-running or unknown."""
        async def work():
            rows = await self._rows("SELECT run_id, sent_at, last FROM session_ends WHERE user_id = ? AND place_id = ? AND order_id = ?",
                                    (user_id, place_id, order_id))
            if not rows:
                return False
            run_id, sent, last = rows[0]
            wish = (user_id, place_id, run_id)
            if said in ("ended", "not-ours"):
                await self._db.execute("DELETE FROM session_ends WHERE user_id = ? AND place_id = ? AND run_id = ?", wish)
                # End all speaks of what was there when it was sent, not of later starts.
                await self._db.execute(
                    "UPDATE session_starts SET state = 'ended', others_may_run = ?, changed_at = ? WHERE user_id = ? AND place_id = ? AND "
                    "state NOT IN ('failed', 'ended', 'waiting') AND ((? = '' AND made_at <= ?) OR id = ?)",
                    (int(others), _clock(), *wish, sent, run_id))
            elif run_id or last:
                await self._db.execute("UPDATE session_ends SET said = ? WHERE user_id = ? AND place_id = ? AND run_id = ?", (said, *wish))
            else:
                # Sent again it would also end what is started from now on. So
                # from here on each session it was meant for is asked for alone.
                await self._db.execute(
                    "INSERT INTO session_ends (place_id, run_id, user_id, said, asked_at) "
                    "SELECT place_id, id, user_id, ?, ? FROM session_starts "
                    "WHERE user_id = ? AND place_id = ? AND made_at <= ? AND state NOT IN ('failed', 'ended', 'waiting') "
                    "ON CONFLICT (user_id, place_id, run_id) DO UPDATE SET said = excluded.said",
                    (said, _clock(), user_id, place_id, sent))
                await self._db.execute("DELETE FROM session_ends WHERE user_id = ? AND place_id = ? AND run_id = ''", (user_id, place_id))
            await self._drop_if_over(user_id, place_id)
            return True
        return await self._write(work, what="answer an end")

    # -- going away ----------------------------------------------------------

    async def forget_device(self, device_id: str) -> None:
        """Unpaired or blocked: nothing it ordered begins, and what it started
        without checks is ended. The log stays."""
        async def work():
            await self._db.execute("DELETE FROM session_start_places WHERE device_id = ?", (device_id,))
            await self._db.execute(
                "UPDATE session_starts SET state = 'failed', error = 'the device was removed', changed_at = ? "
                "WHERE device_id = ? AND state = 'waiting'", (_clock(), device_id))
            for run_id, place_id, user_id in await self._rows(
                    "SELECT id, place_id, user_id FROM session_starts WHERE device_id = ? AND risky = 1 "
                    "AND state NOT IN ('failed', 'ended')", (device_id,)):
                await self._ask_end(user_id, place_id, run_id)
        await self._write(work, what="forget a device's sessions")

    async def forget_devices_except(self, paired: set[str]) -> None:
        """At start: the controller may have stopped between the two steps."""
        rows = await self._read(
            "SELECT device_id FROM session_start_places UNION SELECT device_id FROM session_starts "
            "WHERE risky = 1 AND state NOT IN ('failed', 'ended')")
        for (device_id,) in rows:
            if device_id not in paired:
                await self.forget_device(device_id)

    async def leaving(self, user_id: str) -> None:
        """Noted before the account is deleted."""
        async def work():
            await self._db.execute("INSERT OR REPLACE INTO session_people_leaving (user_id, places) VALUES (?, '[]')", (user_id,))
        await self._write(work, what="note that a person leaves")

    async def stays(self, user_id: str) -> None:
        async def work():
            await self._db.execute("DELETE FROM session_people_leaving WHERE user_id = ?", (user_id,))
        await self._write(work, what="note that a person stays")

    async def people_leaving(self) -> set[str]:
        return {r[0] for r in await self._read("SELECT user_id FROM session_people_leaving")}

    async def remove_user(self, user_id: str) -> None:
        """The log goes. One last End all outlives the account, with nothing but
        ids in it, until the place has confirmed it: for each place that has a
        credential or where something may run. Nobody else could fetch one."""
        async def work():
            known = [r[0] for r in await self._rows(
                "SELECT place_id FROM session_place_keys WHERE user_id = ?1 "
                f"UNION SELECT place_id FROM session_starts WHERE user_id = ?1 AND {OPEN} ORDER BY place_id", (user_id,))]
            for table in ("session_start_places", "session_starts", "session_ends", "session_people_leaving"):
                await self._db.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
            await self._db.executemany(
                "INSERT INTO session_ends (place_id, run_id, user_id, last, asked_at) VALUES (?, '', ?, 1, ?)",
                [(p, user_id, _clock()) for p in known])
            for place_id in known:
                self.ring(place_id)
        await self._write(work, what="remove a person's sessions")

    async def left_behind(self) -> list[dict]:
        """For admins: places that have not confirmed the last End all of a removed person."""
        return [{"place_id": p, "asked_at": a, "sent": bool(s), "said": said} for p, a, s, said in await self._read(
            "SELECT place_id, asked_at, sent_at, said FROM session_ends WHERE last = 1 ORDER BY asked_at, place_id")]
