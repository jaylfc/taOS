"""An update the controller asked this worker for, in the answer to a heartbeat.

The worker opens no port, so the heartbeat is the only way to it. The order is
kept in ``update-request.json`` in the state folder together with how it ended,
and every heartbeat says so again: an answer that got lost is not lost for good.
The update itself is the worker's own self-update; this only starts it, with
the exact commit, once per order. Only an order signed for this worker counts.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_text, durable_replace
from tinyagentos.cluster_update.machine import machine_mark
from tinyagentos.cluster_update.orders import check

logger = logging.getLogger(__name__)

REQUEST_FILE = "update-request.json"
TRIGGER_FILE = "update-trigger.json"
#: The trigger while its start is not on disk yet: nothing runs it under this name.
WAITING_FILE = "update-trigger.waiting.json"
CLAIMED_FILE = "update-trigger.claimed.json"
#: The claimed trigger of an order that has ended, though its end could not be written.
ENDED_FILE = "update-trigger.ended.json"
LOST = "how the update ended could not be kept"
#: One value per start of the worker: the controller sees a restart by it.
BOOT = uuid.uuid4().hex

_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_BRANCH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]{0,200}$")
ACCEPTED = "accepted"
_REMEMBERED = 50   # ids of ended orders; older ones are refused by their time

# One thread for every write here: off the event loop, and in the order asked for.
_WRITER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="update-order")
#: How an order ended when that could not be written: said until this process ends.
_unsaved: dict[Path, dict] = {}


def is_commit(value) -> bool:
    return isinstance(value, str) and bool(_COMMIT.match(value))


@lru_cache(maxsize=1)
def running_commit() -> str | None:
    """The commit this process was started from. Read once, so that an update
    waiting on disk for the restart is not taken for the running version."""
    try:
        done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent,
                              capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = done.stdout.strip()
    return found if done.returncode == 0 and _COMMIT.match(found) else None


def _read(state_dir: Path) -> dict | None:
    if Path(state_dir) in _unsaved:
        return _unsaved[Path(state_dir)]
    try:
        kept = json.loads((Path(state_dir) / REQUEST_FILE).read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.warning("update order: the kept order cannot be read")
        return None
    return kept if isinstance(kept, dict) else None


def report(state_dir: Path) -> dict:
    """The part of ``update_state`` in every heartbeat that the update plan reads."""
    kept = _read(state_dir)
    return {"commit": running_commit(), "boot": BOOT, "machine": machine_mark(),
            "request": {k: kept.get(k) for k in ("id", "state", "reason")} if kept else None}


def _under_way(state_dir: Path) -> bool:
    return any((state_dir / name).exists() for name in (CLAIMED_FILE, ENDED_FILE, "update-in-progress.json"))


def _start(state_dir: Path, kept: dict) -> None:
    """Keep the order, then its trigger under a name nothing runs, then "started".
    Only then does the trigger get its real name: an order that ran is always known
    as started, and a stop anywhere in between is found by ``recover``."""
    atomic_write_text(state_dir / REQUEST_FILE, json.dumps(kept))
    _unsaved.pop(state_dir, None)
    # graceful false: the controller sends the order only when no work is left.
    atomic_write_text(state_dir / WAITING_FILE, json.dumps(
        {"target_ref": f"origin/{kept['branch']}", "commit": kept["commit"], "graceful": False,
         "requested_by": "controller"}))
    atomic_write_text(state_dir / REQUEST_FILE, json.dumps({**kept, "started": True}))
    durable_replace(state_dir / WAITING_FILE, state_dir / TRIGGER_FILE)


def _well_formed(order: dict) -> bool:
    ident, branch = order.get("id"), order.get("branch")
    return (isinstance(ident, str) and bool(_ID.match(ident)) and is_commit(order.get("commit"))
            and isinstance(branch, str) and bool(_BRANCH.match(branch)))


def accept(state_dir: Path, order: dict) -> bool:
    """Take a checked order once. True when an update was started for it."""
    state_dir, ident = Path(state_dir), order["id"]
    kept = _read(state_dir) or {}
    ended = kept.get("ended") or []
    if ident in ended or _under_way(state_dir):
        return False
    if kept.get("id") == ident and (kept.get("state") != ACCEPTED or kept.get("started")
                                    or (state_dir / TRIGGER_FILE).exists()):
        return False
    if kept.get("id") not in (None, ident):
        ended = [*ended, kept["id"]][-_REMEMBERED:]
    state_dir.mkdir(parents=True, exist_ok=True)
    _start(state_dir, {"id": ident, "commit": order["commit"], "branch": order["branch"],
                       "state": ACCEPTED, "reason": "", "ended": ended})
    logger.info("update order %s taken: %s", ident, order["commit"][:12])
    return True


def finish(state_dir: Path, state: str, reason: str = "") -> None:
    """Keep how the order ended: success, rollback or failed. The first answer stands.

    When that cannot be written, the claimed trigger gets another name, which needs
    no room on the disk. An update that was cut off is resumed from its claim after
    a restart; one that has ended must not be."""
    state_dir, kept = Path(state_dir), _read(state_dir)
    if kept and kept.get("state") == ACCEPTED:
        if (state_dir / ENDED_FILE).exists():   # it ended before this start of the worker
            state, reason = "failed", LOST
        kept = _unsaved[state_dir] = {**kept, "state": state, "reason": reason[:500]}
        try:
            atomic_write_text(state_dir / REQUEST_FILE, json.dumps(kept))
        except Exception:
            if (state_dir / CLAIMED_FILE).exists():
                durable_replace(state_dir / CLAIMED_FILE, state_dir / ENDED_FILE)
            raise
        del _unsaved[state_dir]
        (state_dir / ENDED_FILE).unlink(missing_ok=True)


def settled(state_dir: Path) -> bool:
    """True when the last order has ended, however it ended."""
    kept = _read(state_dir)
    return kept is not None and kept.get("state") != ACCEPTED


def _left_open(state_dir: Path) -> dict | None:
    """The kept order that has no end, though nothing is at work on it."""
    kept, state_dir = _read(state_dir), Path(state_dir)
    if not kept or kept.get("state") != ACCEPTED or not _well_formed(kept):
        return None
    return None if (state_dir / TRIGGER_FILE).exists() or _under_way(state_dir) else kept


def _keep_end(state_dir: Path) -> None:
    """The last order has ended, but only the name of its trigger could say so."""
    state_dir, kept = Path(state_dir), _read(state_dir)
    if kept and kept.get("state") == ACCEPTED:
        finish(state_dir, "failed", LOST)
    elif state_dir in _unsaved:
        try:
            atomic_write_text(state_dir / REQUEST_FILE, json.dumps(kept))
        except OSError:
            return   # logged the first time; asked again every few seconds
        del _unsaved[state_dir]
    (state_dir / ENDED_FILE).unlink(missing_ok=True)


def _recover(state_dir: Path) -> None:
    state_dir, kept = Path(state_dir), _left_open(state_dir)   # looked at again, behind every earlier write
    if kept is None:
        return
    if kept.get("started") and (state_dir / WAITING_FILE).exists():   # stopped right before it could run
        durable_replace(state_dir / WAITING_FILE, state_dir / TRIGGER_FILE)
        return
    if kept.get("started"):   # never run it a second time on a guess
        finish(state_dir, "failed", LOST)
        return
    logger.warning("update order %s was kept but not started; starting it now", kept["id"])
    _start(state_dir, kept)


async def _write(what: str, work, *args) -> bool:
    """Run *work* off the loop. A full disk is logged and never raised: what comes
    after this (undoing an update, taking work again) matters more."""
    try:
        return bool(await asyncio.get_running_loop().run_in_executor(_WRITER, work, *args))
    except Exception:  # noqa: BLE001
        logger.exception("update order: %s could not be written", what)
        return False


async def take(state_dir: Path, order, name: str, key: bytes | None) -> bool:
    """An order from the answer to a heartbeat, if it is signed for this worker."""
    if not isinstance(order, dict):
        return False
    wrong = check(order, name, key) or ("" if _well_formed(order) else "it is not well formed")
    if wrong:
        logger.warning("update order refused: %s", wrong)
        return False
    return await _write("the order", accept, state_dir, order)


async def settle(state_dir: Path, state: str, reason: str = "") -> None:
    await _write("how the update ended", finish, state_dir, state, reason)


async def recover(state_dir: Path) -> None:
    """Start an order that was kept, but whose trigger was never written. One that
    ran without leaving its end is reported as failed."""
    if (Path(state_dir) / ENDED_FILE).exists():
        await _write("how the update ended", _keep_end, state_dir)
    if _left_open(state_dir) is not None:   # asked every few seconds: nearly always there is none
        await _write("the saved order", _recover, state_dir)
