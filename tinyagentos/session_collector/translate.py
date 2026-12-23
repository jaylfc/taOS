"""A ``tuiui ps`` row -> the row the controller accepts, built field by field.

Nothing is copied by default: titles, commands, arguments, paths, session ids
and questions stay on the machine.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import PurePosixPath

from pydantic import ValidationError

from tinyagentos.coding_live.wire import KNOWN_STATES, Row

_HOMES = ("home", "Users")


def project_of(folder: object, home: str | None) -> str | None:
    """The last part of a working directory, or None when that part could be a
    user name (a home directory) or says nothing."""
    if not isinstance(folder, str) or not folder.startswith("/"):
        return None
    path = PurePosixPath(folder)
    # Any ``home`` or ``Users`` folder, wherever it is mounted, holds user names.
    if path.parent.name in _HOMES or str(path) in ("/", "/root"):
        return None
    if home:
        homes = (PurePosixPath(home), PurePosixPath(os.path.realpath(home)))
        if path in homes or path.name in {h.name for h in homes}:
            return None
    return path.name


def _since(ms: object) -> str | None:
    if type(ms) is not int or ms <= 0:  # 0: tuiui does not know
        return None
    try:
        return datetime.fromtimestamp(ms // 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, ValueError, OSError):
        return None


def _state(state: object) -> str:
    """One of the known words; tuiui's own text never leaves the machine."""
    if state == "blocked":
        return "waiting"
    return state if isinstance(state, str) and state in KNOWN_STATES else "unknown"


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
        "state": _state(state),
        "state_since": _since(app.get("state_since")),
    }
    for name in ("tool_pid", "tool_started"):
        if type(app.get(name)) is int:
            out[name] = app[name]
    # The controller's own rules, applied here: one odd row must not get the
    # whole message refused.
    for _ in range(4):  # three optional fields to clear, then the last look
        try:
            Row.model_validate(out)
            return out
        except ValidationError as exc:
            field = exc.errors()[0]["loc"][0]
            if field not in ("project", "tool_pid", "tool_started"):
                return None
            out[field] = None
    return None
