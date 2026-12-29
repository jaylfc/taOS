# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the running service tells `taos-power status`: a small file in the runtime folder."""
import json
import os
import sys

from . import settings


def log(msg):
    print("taos-power: " + msg, file=sys.stderr, flush=True)


def path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "taos-power", "state.json")


def write(obj):
    settings.write_atomic(path(), obj)


def start_time(pid):
    """When process `pid` started (field 22 of /proc/<pid>/stat), or None. The name before it may hold spaces and
    brackets, so the fields are counted from the last ")"."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            data = f.read()
        return int(data[data.rindex(b")") + 1:].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def read():
    """The service's state, or None when it is not running (a stale file from a dead process counts as not running,
    also when another process has its id now)."""
    try:
        with open(path(), encoding="utf-8") as f:
            obj = json.load(f)
        os.kill(int(obj["pid"]), 0)
        if "start" in obj and obj["start"] != start_time(int(obj["pid"])):
            return None
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None
    return obj


def screensaver_lock(running):
    """Whether a lock counted from saver_start may be promised, given `read()`:
    "counted"        a live service that knows the rule, has proved which process it is, and has its timers armed
    "not connected"  such a service, but without the compositor, so nothing is armed
    "sign in"        no such service. After an update the old one runs on until the next sign-in and ignores it."""
    running = running or {}
    rules = running.get("rules")
    if not (isinstance(rules, int) and rules >= settings.RULES and "start" in running):
        return "sign in"
    return "counted" if running.get("engine") == "running" else "not connected"


def remove():
    try:
        os.unlink(path())
    except FileNotFoundError:
        pass
