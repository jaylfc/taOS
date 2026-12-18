"""Startup refresh of the installed graceful-stop files.

A process that can write the installed stop script and the systemd drop-in
refreshes them, same as before. The service user cannot write
``/usr/local/bin`` or ``/etc``, so that attempt can never succeed there and
must not raise or dump a traceback. The write belongs to the privileged
install (``scripts/install-server.sh``) and to ``/api/settings/update``.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

_SKIP_LOG = (
    "startup graceful-stop refresh skipped: cannot write %s; "
    "the privileged install step (scripts/install-server.sh) and the "
    "update route (/api/settings/update) write the stop script and the systemd drop-in"
)


def _can_create(path: Path) -> bool:
    """True when ``path`` can be created or replaced by this process."""
    current = path.parent
    while not current.exists():
        parent = current.parent
        if parent == current:
            return False
        current = parent
    if not current.is_dir() or not os.access(current, os.W_OK | os.X_OK):
        return False
    if path.exists() and not os.access(path, os.W_OK):
        return False
    return True


def _write_block(project_dir: Path) -> str | None:
    """Path we cannot write, or None when the refresh may proceed.

    No installed unit means there is nothing to write. A unit we cannot
    read is left to the refresh, which reports that read failure.
    """
    from tinyagentos.routes.settings import (
        _DROPIN_NAME,
        _dropin_text,
        _installed_scope,
    )

    found = _installed_scope(project_dir)
    if found is None:
        return None
    _scope, unit, script = found
    if not _can_create(script):
        return str(script)
    try:
        unit_text = unit.read_text()
    except OSError:
        return None
    if _dropin_text(unit_text) is None:
        return None
    dropin = unit.parent / (unit.name + ".d") / _DROPIN_NAME
    if not _can_create(dropin):
        return str(dropin)
    return None


async def refresh_installed_stop_files(project_dir: Path, notifications=None) -> dict:
    """Refresh the stop script and drop-in, or log once and return.

    Never raises for a permissions failure. When this process cannot write
    the destinations, one info line names the install and update steps that
    do the write. Other failures (a daemon-reload the service manager
    refused) are still reported, as they were before.
    """
    project_dir = Path(project_dir)
    blocked = _write_block(project_dir)
    if blocked:
        logger.info(_SKIP_LOG, blocked)
        return {"scope": None, "changed": [], "problems": []}

    from tinyagentos.routes.settings import _refresh_stop_artifacts_for_update

    result = await _refresh_stop_artifacts_for_update(project_dir)
    if result.problems:
        logger.warning(
            "startup graceful-stop refresh: %s", " | ".join(result.problems)
        )
        if notifications is not None:
            await notifications.add(
                title="Could not refresh the graceful-stop files",
                message=" | ".join(result.problems),
                level="warning",
                source="system.lifecycle",
            )
    return result.as_dict()
