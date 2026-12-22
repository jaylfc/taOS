"""A ``tuiui ps`` row -> the row the controller accepts, built field by field.

Nothing is copied by default: titles, commands, arguments, paths, session ids
and questions stay on the machine.
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import PurePosixPath

from pydantic import ValidationError

from tinyagentos.coding_live.wire import Row

_HOMES = (PurePosixPath("/home"), PurePosixPath("/Users"))


def project_of(folder: object, home: str | None) -> str | None:
    """The last part of a working directory, or None when that part could be a
    user name (a home directory) or says nothing."""
    if not isinstance(folder, str) or not folder.startswith("/"):
        return None
    path = PurePosixPath(folder)
    if path.parent in _HOMES or str(path) in ("/", "/root") or (home and path == PurePosixPath(home)):
        return None
    return path.name


def _since(ms: object) -> str | None:
    if type(ms) is not int or ms <= 0:  # 0: tuiui does not know
        return None
    try:
        return datetime.fromtimestamp(ms // 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, ValueError, OSError):
        return None


def wire_row(app: dict, instance: str, run: str, *, home: str | None) -> dict | None:
    """None: this app is not reported (no coding tool, ended, or unreadable)."""
    state = app.get("state")
    if not app.get("tool") or app.get("alive") is not True or state == "exited":
        return None
    out = {
        "instance": instance,
        "run": run,
        "id": str(app["id"]) if type(app.get("id")) is int else None,
        "tool": app["tool"],
        "project": project_of(app.get("tool_cwd") or app.get("cwd"), home),
        "state": "waiting" if state == "blocked" else state if isinstance(state, str) else "unknown",
        "state_since": _since(app.get("state_since")),
    }
    for name in ("tool_pid", "tool_started"):
        if type(app.get(name)) is int:
            out[name] = app[name]
    # The controller's own rules, applied here: one odd row must not get the
    # whole message refused.
    for _ in range(3):
        try:
            Row.model_validate(out)
            return out
        except ValidationError as exc:
            field = exc.errors()[0]["loc"][0]
            if field not in ("project", "tool_pid", "tool_started"):
                return None
            out[field] = None
    return None
