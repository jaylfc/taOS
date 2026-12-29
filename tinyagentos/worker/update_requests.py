"""An update the controller asked this worker for, in the answer to a heartbeat.

The worker opens no port, so the heartbeat is the only way to it. The order is
kept in ``update-request.json`` in the state folder together with how it ended,
and every heartbeat says so again: an answer that got lost is not lost for good.
The update itself is the worker's own self-update; this only starts it, with
the exact commit, once per order.
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import uuid
from functools import lru_cache
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.cluster_update.machine import machine_mark

logger = logging.getLogger(__name__)

REQUEST_FILE = "update-request.json"
TRIGGER_FILE = "update-trigger.json"
#: One value per start of the worker: the controller sees a restart by it.
BOOT = uuid.uuid4().hex

_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_BRANCH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]{0,200}$")
ACCEPTED = "accepted"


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


def accept(state_dir: Path, order) -> bool:
    """Take an order once. True when an update was started for it."""
    if not isinstance(order, dict):
        return False
    ident, commit, branch = order.get("id"), order.get("commit"), order.get("branch")
    if not (isinstance(ident, str) and _ID.match(ident) and is_commit(commit)
            and isinstance(branch, str) and _BRANCH.match(branch)):
        logger.warning("update order refused: it is not well formed")
        return False
    state_dir = Path(state_dir)
    kept = _read(state_dir)
    if kept and kept.get("id") == ident and not (kept.get("state") == ACCEPTED and _never_started(state_dir)):
        return False
    state_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(state_dir / REQUEST_FILE, json.dumps(
        {"id": ident, "commit": commit, "branch": branch, "state": ACCEPTED, "reason": ""}))
    # graceful false: the controller sends the order only when no work is left.
    atomic_write_text(state_dir / TRIGGER_FILE, json.dumps(
        {"target_ref": f"origin/{branch}", "commit": commit, "graceful": False, "requested_by": "controller"}))
    logger.info("update order %s taken: %s", ident, commit[:12])
    return True


def _never_started(state_dir: Path) -> bool:
    """The worker stopped between keeping the order and starting it."""
    return not any((state_dir / name).exists() for name in
                   (TRIGGER_FILE, "update-trigger.claimed.json", "update-in-progress.json"))


def finish(state_dir: Path, state: str, reason: str = "") -> None:
    """Keep how the order ended: success, rollback or failed. The first answer stands."""
    kept = _read(state_dir)
    if kept and kept.get("state") == ACCEPTED:
        atomic_write_text(Path(state_dir) / REQUEST_FILE, json.dumps({**kept, "state": state, "reason": reason[:500]}))


def settled(state_dir: Path) -> bool:
    """True when the last order has ended, however it ended."""
    kept = _read(state_dir)
    return kept is not None and kept.get("state") != ACCEPTED
