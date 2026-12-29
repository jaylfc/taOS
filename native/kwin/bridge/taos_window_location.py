# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where a window runs, from its process id: the location the KWin bridge gives every window.

The value is the raw X-taOS-Location a launcher of that place resolves to (native/shell/common/location.h):
"host", "app-group:<name>", "container:<name>", or "" when it cannot be known. Unknown is never "host".

A window of a container reaches the compositor through the container runtime's socket proxy, so the pid KWin
reports is that proxy: `incusd forkproxy -- <pid> <fd> <listen> <pid> <fd> <connect> ...`. The first pid is
the listening side, inside the container; its cgroup names the container (lxc.payload.<name>).

Only /proc is read: no call to the runtime, nothing that can wait.
"""
import json
import os
import re

_PAYLOAD = re.compile(r"lxc\.payload\.([^/\n]+)")
_GROUP_PREFIX = "appgroup-"
_DEFAULT_CONTAINER = "user-apps"   # the container of the default app group (appgroups.h)


class Locator:
    def __init__(self, proc="/proc"):
        self.proc = proc
        self.known = {}   # pid -> (start time, location)

    def _read(self, pid, name):
        try:
            with open(os.path.join(self.proc, str(pid), name), "rb") as f:
                return f.read().decode("utf-8", errors="replace")
        except OSError:
            return None

    def _started(self, pid):
        stat = self._read(pid, "stat")
        if not stat:
            return None
        fields = stat[stat.rfind(")") + 1:].split()   # the name may hold spaces and brackets
        return fields[19] if len(fields) > 19 else None

    def location(self, pid):
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return ""
        started = self._started(pid)
        if started is None:
            return ""
        seen = self.known.get(pid)
        if seen and seen[0] == started:
            return seen[1]
        where = self._look(pid)
        if where:   # unknown is asked again: a container may only just be starting
            self.known[pid] = (started, where)
        return where

    def keep(self, pids):
        """Forget every pid that has no window any more."""
        self.known = {p: v for p, v in self.known.items() if p in pids}

    def _look(self, pid):
        cmdline = self._read(pid, "cmdline")
        if not cmdline:
            return ""
        argv = cmdline.rstrip("\0").split("\0")
        if argv[1:2] == ["forkproxy"]:
            try:
                inside = int(argv[argv.index("--") + 1])
            except (ValueError, IndexError):
                return ""
            cgroup = self._read(inside, "cgroup")
            found = _PAYLOAD.search(cgroup or "")
            return _place(found.group(1)) if found else ""
        cgroup = self._read(pid, "cgroup")
        if not cgroup:
            return ""
        found = _PAYLOAD.search(cgroup)
        return _place(found.group(1)) if found else "host"


def _place(container):
    name = container.rsplit("_", 1)[-1]   # "<project>_<name>" outside the default project; names hold no "_"
    if name == _DEFAULT_CONTAINER:
        return "app-group:default"
    if name.startswith(_GROUP_PREFIX):
        return "app-group:" + name[len(_GROUP_PREFIX):]
    return "container:" + name


def annotate(payload, locator):
    """The window script's list with a "location" on every window; a payload that cannot be read is kept."""
    try:
        state = json.loads(payload)
        windows = state["windows"]
        for w in windows:
            w["location"] = locator.location(w.get("pid"))
        locator.keep({w.get("pid") for w in windows})
    except (ValueError, KeyError, TypeError, AttributeError):
        return payload
    return json.dumps(state, separators=(",", ":"))
