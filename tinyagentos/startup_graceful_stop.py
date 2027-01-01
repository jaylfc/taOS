"""Startup refresh of the installed graceful-stop files.

A process that can write the installed stop script and the systemd drop-in
refreshes them, same as before. The service user cannot write
``/usr/local/bin`` or ``/etc``, so that attempt can never succeed there and
must not raise or dump a traceback. The write belongs to the privileged
install (``scripts/install-server.sh``).
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

_SKIP_LOG = (
    "startup graceful-stop refresh skipped: cannot write %s; "
    "the next update refreshes the stop script and the systemd drop-in "
    "through the maintenance runner"
)
_NO_RUNNER_LOG = (
    "startup graceful-stop refresh skipped: cannot write %s; "
    "the maintenance runner is missing, so the next update cannot refresh "
    "these files either; run scripts/install-server.sh again to refresh the "
    "stop script and the systemd drop-in"
)


def _skip_log_and_notice(paths: str) -> tuple[str, str]:
    """The log line and notification for an unwritable stop destination.

    "The next update refreshes the files" is only true when the root
    maintenance runner is installed (maint.availability() == ready): without
    it the update hands the refresh to nobody. With no runner, say so plainly
    and keep the old install-server.sh advice.
    """
    from tinyagentos import maint

    if maint.availability().get("mode") == "ready":
        return (
            _SKIP_LOG % paths,
            f"Cannot write {paths}. The next update refreshes the stop "
            "script and the systemd drop-in through the maintenance runner.",
        )
    return (
        _NO_RUNNER_LOG % paths,
        f"Cannot write {paths}. The maintenance runner is missing, so the "
        "next update cannot refresh these files either; run "
        "scripts/install-server.sh again to refresh the stop script and the "
        "systemd drop-in.",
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


def _refresh_plan(project_dir: Path) -> tuple[bool, dict[str, Path]]:
    """(needs_refresh, blocked).

    ``blocked`` maps "script"/"dropin" to the path that cannot be written.
    ``needs_refresh`` covers the rest: something to write, or to report.
    """
    from tinyagentos.routes.settings import _installed_scope

    found = _installed_scope(project_dir)
    if found is None:
        return False, {}
    _scope, unit, script_dest = found

    needs = False
    blocked: dict[str, Path] = {}
    try:
        shipped = (project_dir / "scripts" / "taos-graceful-stop.sh").read_bytes()
    except OSError:
        needs = True  # cannot compare: the refresh reports it
    else:
        script_needs, script_blocked = _script_needs_refresh(script_dest, shipped)
        if script_blocked is not None:
            blocked["script"] = script_blocked
        else:
            needs = script_needs

    try:
        unit_text = unit.read_text()
    except OSError:
        return True, blocked  # unreadable unit: the refresh reports it

    dropin_needs, dropin_blocked = _dropin_needs_refresh(unit_text, unit)
    if dropin_blocked is not None:
        blocked["dropin"] = dropin_blocked
    else:
        needs = needs or dropin_needs
    return needs, blocked


async def refresh_installed_stop_files(project_dir: Path, notifications=None) -> dict:
    """Refresh the stop script and drop-in. Never raises for a file problem.

    A destination this process cannot write gets one info line and one
    notification naming the install step that does the write; the other
    file is still refreshed. Anything else (an undecodable file, a refused
    daemon-reload) is returned in ``problems`` and reported.
    """
    project_dir = Path(project_dir)
    try:
        needs_refresh, blocked = _refresh_plan(project_dir)
    except Exception:  # noqa: BLE001 - the refresh below hits it again and reports it
        needs_refresh, blocked = True, {}
    if blocked:
        paths = " and ".join(str(path) for path in blocked.values())
        log_line, notice = _skip_log_and_notice(paths)
        logger.info("%s", log_line)
        if notifications is not None:
            await notifications.add(
                title="Graceful-stop files need refresh",
                message=notice,
                level="warning",
                source="system.lifecycle",
            )
    if not needs_refresh:
        return {"scope": None, "changed": [], "problems": []}

    from tinyagentos.routes.settings import _refresh_stop_artifacts_for_update

    result = await _refresh_stop_artifacts_for_update(project_dir, frozenset(blocked))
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
