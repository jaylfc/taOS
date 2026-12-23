"""The PIN with which a person allows something risky from a device.

It is not the sign-in PIN of ``auth.py``: that one counts at the console only,
because a short PIN is worth little over a network. This one never signs
anybody in. It confirms one order of a device that is already paired.

Four digits are ten thousand guesses, so tries are counted per person, over all
devices, in the database. A try is counted before it is compared: a process that
dies in between, or many requests at once, win nothing.

Whoever has the file, or a backup of it, finds four digits within minutes,
whatever the hash. So this database is never synced to another machine.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

from tinyagentos.auth import hash_password, verify_password
from tinyagentos.base_store import BaseStore

logger = logging.getLogger(__name__)

MAX_TRIES = 10  # then off, until its owner opens it in a signed-in browser
_PAUSES = {5: 60, 6: 300, 7: 900, 8: 3600, 9: 6 * 3600}  # after so many wrong ones, seconds
# A right PIN clears the count above. This one stays, or somebody with a stolen
# device could try a few between two uses by the owner and nobody would notice.
TELL_MISTAKES = 5
MAX_MISTAKES = 20
_REMEMBERED_S = 30 * 86400
_PIN = re.compile(r"[0-9]{4}")

_clock = time.time  # replaced in tests


@dataclass(frozen=True)
class PinResult:
    ok: bool
    reason: str = ""  # invalid, not_set, wrong, wait, off, changed
    left: int = MAX_TRIES
    wait_s: int = 0
    just_off: bool = False
    mistakes: int = 0  # in the last thirty days, this one included


def _easy(pin: str) -> bool:
    """One digit four times, or four in a row: the first ones anybody tries."""
    steps = {int(b) - int(a) for a, b in zip(pin, pin[1:])}
    return steps in ({0}, {1}, {-1})


async def _compare(pin: str, hashed: str) -> bool:
    return await asyncio.to_thread(verify_password, pin, hashed)


class OrderPinStore(BaseStore):
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS order_pins (
        user_id TEXT PRIMARY KEY,
        pin_hash TEXT NOT NULL,
        wrong INTEGER NOT NULL DEFAULT 0,
        wait_until REAL NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS order_pin_mistakes (
        user_id TEXT NOT NULL,
        at REAL NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_order_pin_mistakes ON order_pin_mistakes(user_id);
    """
    AUTOCOMMIT = True  # every write goes through _immediate_write

    async def _write(self, work, *, what: str):
        # A caller that is cancelled must not leave the transaction open.
        task = asyncio.ensure_future(self._immediate_write(work, what=what))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        return await asyncio.shield(task)

    async def _row(self, user_id: str) -> tuple | None:
        async with await self._db.execute(
                "SELECT pin_hash, wrong, wait_until FROM order_pins WHERE user_id = ?",
                (user_id,)) as cur:
            return await cur.fetchone()

    async def _mistakes(self, user_id: str) -> int:
        """Wrong tries of the last thirty days. Only inside a write."""
        await self._db.execute("DELETE FROM order_pin_mistakes WHERE user_id = ? AND at < ?",
                               (user_id, _clock() - _REMEMBERED_S))
        async with await self._db.execute(
                "SELECT COUNT(*) FROM order_pin_mistakes WHERE user_id = ?", (user_id,)) as cur:
            return (await cur.fetchone())[0]

    async def _forget(self, user_id: str) -> None:
        await self._db.execute("DELETE FROM order_pin_mistakes WHERE user_id = ?", (user_id,))

    async def _wait(self, user_id: str, wrong: int, until: float) -> int:
        """Seconds left of the pause. Only inside a write."""
        now, pause = _clock(), _PAUSES.get(wrong, 0)
        if until - now > pause:
            # The clock was set back. Without a new end the pause would last
            # until the old time comes round again.
            until = now + pause
            await self._db.execute("UPDATE order_pins SET wait_until = ? WHERE user_id = ?", (until, user_id))
        return max(0, int(-(-(until - now) // 1)))

    async def set_pin(self, user_id: str, pin: str) -> bool:
        """True if there was one before."""
        if not _PIN.fullmatch(pin):
            raise ValueError("The PIN needs four digits")
        if _easy(pin):
            raise ValueError("This PIN is too easy to guess")
        hashed = await asyncio.to_thread(hash_password, pin)

        async def work():
            before = await self._row(user_id)
            await self._forget(user_id)
            await self._db.execute(
                "INSERT INTO order_pins (user_id, pin_hash) VALUES (?, ?) ON CONFLICT (user_id) "
                "DO UPDATE SET pin_hash = excluded.pin_hash, wrong = 0, wait_until = 0",
                (user_id, hashed))
            return before is not None

        return await self._write(work, what="set order pin")

    async def remove(self, user_id: str) -> bool:
        """True if there was one."""
        async def work():
            await self._forget(user_id)
            cur = await self._db.execute("DELETE FROM order_pins WHERE user_id = ?", (user_id,))
            return cur.rowcount > 0

        return await self._write(work, what="remove order pin")

    async def unlock(self, user_id: str) -> bool:
        """True if there is one."""
        async def work():
            await self._forget(user_id)
            cur = await self._db.execute(
                "UPDATE order_pins SET wrong = 0, wait_until = 0 WHERE user_id = ?", (user_id,))
            return cur.rowcount > 0

        return await self._write(work, what="unlock order pin")

    async def state(self, user_id: str) -> dict:
        async def work():
            row = await self._row(user_id)
            if row is None:
                return {"set": False, "off": False, "wait_s": 0, "left": MAX_TRIES}
            _, wrong, until = row
            left = max(0, min(MAX_TRIES - wrong, MAX_MISTAKES - await self._mistakes(user_id)))
            off = left == 0
            return {"set": True, "off": off, "wait_s": 0 if off else await self._wait(user_id, wrong, until), "left": left}

        return await self._write(work, what="order pin state")

    async def check(self, user_id: str, pin: str) -> PinResult:
        """Compare one try. Only ``ok`` allows anything, and only the one order
        the PIN came with."""
        if not _PIN.fullmatch(pin):
            return PinResult(False, "invalid")

        async def count():
            row = await self._row(user_id)
            if row is None:
                return PinResult(False, "not_set"), "", 0
            hashed, wrong, until = row
            mistakes = await self._mistakes(user_id)
            if wrong >= MAX_TRIES or mistakes >= MAX_MISTAKES:
                return PinResult(False, "off", 0), "", 0
            if (wait := await self._wait(user_id, wrong, until)) > 0:
                return PinResult(False, "wait", min(MAX_TRIES - wrong, MAX_MISTAKES - mistakes), wait), "", 0
            wrong, mistakes = wrong + 1, mistakes + 1
            pause = _PAUSES.get(wrong, 0)
            await self._db.execute(
                "UPDATE order_pins SET wrong = ?, wait_until = ? WHERE user_id = ?",
                (wrong, _clock() + pause if pause else 0, user_id))
            cur = await self._db.execute("INSERT INTO order_pin_mistakes (user_id, at) VALUES (?, ?)", (user_id, _clock()))
            left = min(MAX_TRIES - wrong, MAX_MISTAKES - mistakes)
            return PinResult(False, "wrong" if left else "off", left, pause if left else 0, not left, mistakes), hashed, cur.lastrowid

        result, hashed, counted = await self._write(count, what="count order pin")
        if not hashed or not await _compare(pin, hashed):
            return result

        async def right():
            await self._db.execute("DELETE FROM order_pin_mistakes WHERE rowid = ? AND user_id = ?", (counted, user_id))
            cur = await self._db.execute(
                "UPDATE order_pins SET wrong = 0, wait_until = 0 WHERE user_id = ? AND pin_hash = ?",
                (user_id, hashed))
            return cur.rowcount > 0

        if not await self._write(right, what="order pin right"):
            return PinResult(False, "changed")  # another PIN was set in the meantime
        return PinResult(True)


async def tell(app_state, user_id: str, title: str, message: str, level: str = "info") -> None:
    """A message to the person. It never holds up what it tells of."""
    notifications = getattr(app_state, "notifications", None)
    if notifications is None:
        return
    try:
        await notifications.add(title=title, message=message, level=level, source="devices", user_id=user_id)
    except Exception:
        logger.warning("order pin: notification failed", exc_info=True)


async def check_for(app_state, user_id: str, pin: str, device_name: str) -> PinResult:
    """``check``, and the person hears of wrong ones: of the first pause, of
    every fifth in thirty days even with right ones between, and when it goes off."""
    result = await app_state.order_pin_store.check(user_id, pin)
    if result.just_off:
        await tell(app_state, user_id, "Your device PIN is switched off",
                   f"It was typed wrong too often, the last time on {device_name}. If that was not you, "
                   "remove that device. Open the PIN again under Cluster, Devices.", "warning")
    elif result.reason == "wrong" and (result.wait_s == _PAUSES[min(_PAUSES)] or result.mistakes % TELL_MISTAKES == 0):
        await tell(app_state, user_id, "Wrong device PIN typed",
                   f"{result.mistakes} times in the last thirty days, the last time on {device_name}. If that was not you, remove that device "
                   "under Cluster, Devices.", "warning")
    return result
