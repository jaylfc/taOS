# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the running service tells `taos-power status`: a small file in the runtime folder."""
import json
import os

from . import settings


def path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "taos-power", "state.json")


def write(obj):
    settings.write_atomic(path(), obj)


def read():
    """The service's state, or None when it is not running (a stale file from a dead process counts as not running)."""
    try:
        with open(path(), encoding="utf-8") as f:
            obj = json.load(f)
        os.kill(int(obj["pid"]), 0)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return obj


def remove():
    try:
        os.unlink(path())
    except FileNotFoundError:
        pass
