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
    "run scripts/install-server.sh again to refresh the stop script and the systemd drop-in"
)


def _can_write_existing_file(path: Path) -> bool:
    """True when this process can overwrite an existing file."""
    return os.access(path, os.W_OK)


def _can_create_in_dir(path: Path) -> bool:
    """True when this process can create or replace a file in path.parent."""
    current = path.parent
    while not current.exists():
        parent = current.parent
        if parent == current:
            return False
        current = parent
    return current.is_dir() and os.access(current, os.W_OK | os.X_OK)


def _can_write_target(path: Path) -> bool:
    """True when path can be written.

    An existing file needs write permission on the file itself. Creating a
    new file needs a writable parent directory.
    """
    if path.exists():
        return _can_write_existing_file(path)
    return _can_create_in_dir(path)


def _script_needs_refresh(script_dest: Path, shipped: bytes) -> tuple[bool, Path | None]:
    """(needs_refresh, blocked_path).

    blocked_path is set when the file differs but cannot be written.
    """
    try:
        current = script_dest.read_bytes()
    except FileNotFoundError:
        current = None
    except OSError:
        # unreadable: let refresh attempt/report as before
        return True, None
    if current == shipped:
        return False, None
    # writing the script may also create a .bak next to it when replacing
    if not _can_write_target(script_dest):
        return True, script_dest
    if current is not None:
        backup = script_dest.with_name(script_dest.name + ".bak")
        if not backup.exists() and not _can_create_in_dir(backup):
            return True, script_dest.parent
        if backup.exists() and not _can_write_existing_file(backup):
            return True, backup
    return True, None


def _dropin_needs_refresh(unit_text: str, unit: Path) -> tuple[bool, Path | None]:
    """(needs_refresh, blocked_path) for the drop-in."""
    from tinyagentos.routes.settings import _DROPIN_NAME, _dropin_text

    wanted = _dropin_text(unit_text)
    if wanted is None:
        return False, None
    dropin_path = unit.parent / (unit.name + ".d") / _DROPIN_NAME
    try:
        existing = dropin_path.read_text()
    except FileNotFoundError:
        existing = None
    except OSError:
        return True, None
    if existing == wanted:
        return False, None
    if not _can_write_target(dropin_path):
        return True, dropin_path
    return True, None


def _refresh_plan(project_dir: Path) -> tuple[bool, Path | None]:
    """(needs_refresh, blocked_path).

    Decides whether the installed script/drop-in differ from what would be
    written, reusing the comparison logic from settings.py.
    """
    from tinyagentos.routes.settings import _installed_scope

    found = _installed_scope(project_dir)
    if found is None:
        return False, None
    _scope, unit, script_dest = found
    shipped_path = project_dir / "scripts" / "taos-graceful-stop.sh"
    try:
        shipped = shipped_path.read_bytes()
    except OSError:
        # cannot compare script; let refresh report
        shipped = None

    needs = False
    blocked: Path | None = None
    if shipped is not None:
        script_needs, script_blocked = _script_needs_refresh(script_dest, shipped)
        needs = needs or script_needs
        if script_blocked is not None:
            blocked = blocked or script_blocked

    try:
        unit_text = unit.read_text()
    except OSError:
        # unreadable unit: let refresh report
        return True, blocked

    dropin_needs, dropin_blocked = _dropin_needs_refresh(unit_text, unit)
    needs = needs or dropin_needs
    if dropin_blocked is not None:
        blocked = blocked or dropin_blocked
    return needs, blocked


async def refresh_installed_stop_files(project_dir: Path, notifications=None) -> dict:
    """Refresh the stop script and drop-in, or log once and return.

    Never raises for a permissions failure. When this process cannot write
    the destinations, one info line names the install step that does the
    write. Other failures (a daemon-reload the service manager refused) are
    still reported, as they were before.
    """
    project_dir = Path(project_dir)
    needs_refresh, blocked = _refresh_plan(project_dir)
    if not needs_refresh:
        return {"scope": None, "changed": [], "problems": []}
    if blocked is not None:
        logger.info(_SKIP_LOG, blocked)
        if notifications is not None:
            await notifications.add(
                title="Graceful-stop files need refresh",
                message=(
                    f"Cannot write {blocked}. Run scripts/install-server.sh again "
                    "to refresh the stop script and the systemd drop-in."
                ),
                level="warning",
                source="system.lifecycle",
            )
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
