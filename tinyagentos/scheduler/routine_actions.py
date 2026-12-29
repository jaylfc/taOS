"""The actions a routine can run: one handler each, keyed by exact command.

A stored command is NEVER run in a shell. The runner dispatches only through
this registry; a command that is not an action here cannot run. Rows that
hold such a command stay in the database, are shown "cannot run", and are
never marked as run.
"""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from typing import Awaitable, Callable

from tinyagentos.data_snapshot import snapshot_data_dir

logger = logging.getLogger(__name__)

_AUTO_BACKUP_KEEP = 7  # how many auto-* snapshots to retain


@dataclass
class RoutineAction:
    id: str
    name: str
    description: str
    handler: Callable[..., Awaitable[None]]


async def _run_backup(app_state) -> None:
    """Snapshot the data dir with the "auto" prefix, then prune old auto
    snapshots down to the most recent _AUTO_BACKUP_KEEP."""
    data_dir = app_state.data_dir
    backup_path = snapshot_data_dir(data_dir, prefix="auto")
    logger.info("scheduled backup: created %s", backup_path)

    backups_root = data_dir / "data-backups"
    auto_backups = sorted(
        (p for p in backups_root.glob("auto-*") if p.is_dir()),
        key=lambda p: p.name,
        reverse=True,
    )
    for stale in auto_backups[_AUTO_BACKUP_KEEP:]:
        try:
            shutil.rmtree(stale)
        except OSError as exc:
            logger.warning("scheduled backup: failed to prune %s: %s", stale, exc)


async def _run_memory_index(app_state) -> None:
    """Bring the memory index up to date through the embed step the product
    already has: re-embed every knowledge item that is not in the ready
    state, via the ingest pipeline's own embed call. Never a shell, never a
    second embedding path."""
    pipeline = getattr(app_state, "ingest_pipeline", None)
    store = getattr(app_state, "knowledge_store", None)
    if pipeline is None or store is None:
        raise RuntimeError("the memory index service is not available")
    items = await store.list_items(limit=1000)
    stale = [it for it in items if it.get("status") != "ready"]
    failures = 0
    for item in stale:
        failures += await pipeline._embed(
            item["id"], item.get("title") or "", item.get("content") or ""
        )
    if failures:
        raise RuntimeError(f"{failures} chunk(s) failed to embed")


ACTIONS: dict[str, RoutineAction] = {
    "create_backup": RoutineAction(
        id="create_backup",
        name="Back up",
        description=(
            "Snapshot the whole data directory and prune the oldest "
            "automatic snapshots."
        ),
        handler=_run_backup,
    ),
    "memory_index": RoutineAction(
        id="memory_index",
        name="Memory index",
        description=(
            "Bring the memory index up to date by embedding content that "
            "is not indexed yet."
        ),
        handler=_run_memory_index,
    ),
}


def list_actions() -> list[dict]:
    """The actions a routine can do: id, plain name, what it does."""
    return [
        {"id": a.id, "name": a.name, "description": a.description}
        for a in ACTIONS.values()
    ]


def is_dispatchable(command: str) -> bool:
    """True when a stored command has a handler and can actually run."""
    return command in ACTIONS


def cannot_run_reason(command: str) -> str:
    """The plain reason a command nobody can run is refused with."""
    return f"cannot run: unknown routine action {command!r}"
