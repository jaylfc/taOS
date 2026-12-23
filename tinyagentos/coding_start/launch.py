"""The program tuiui starts for an order: it opens the folder and becomes the tool.

It gets nothing but the id of an order the service has accepted. The folder is
opened part by part and entered through that handle, so no name is looked up a
second time. The environment is built from nothing.

A folder the tool does not know is trusted only with the person's yes to exactly
the folder that was shown, or if it is the new empty one made for this order.
In every other case the tool starts all the same, and its own question waits for
the person at the computer.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from tinyagentos.coding_start import claude_trust
from tinyagentos.coding_start.catalogue import HARNESSES
from tinyagentos.coding_start.folders import Folder, Refused, Root
from tinyagentos.coding_start.orders import read_private

FIXED = Path("/etc/taos/session-start/place.json")  # root's, read-only for the person's own programs
PENDING = Path("~/.local/state/taos/session-start/pending")
_ID = re.compile(r"[0-9a-f]{32}")
_MAX = 64 * 1024
_SCOPE_S = 3.0


class NotStarted(Exception):
    """Nothing was started; the text says why."""


@dataclass(frozen=True)
class Place:
    home: str
    roots: dict[str, str]

    @classmethod
    def read(cls, path: Path = FIXED, *, owner: int = 0) -> Place:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                info = os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022:
                    raise NotStarted("the fixed file of this place can be changed by others")
                data = json.loads(f.read(_MAX))
            home, roots = data["home"], data["roots"]
            if not all(isinstance(v, str) and v.startswith("/") for v in (home, *roots.values())):
                raise ValueError("not a path")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise NotStarted("the fixed file of this place is not right") from exc
        return cls(os.path.realpath(home), {name: os.path.realpath(root) for name, root in roots.items()})


def started_at(pid: int) -> int:
    """When a process began, in ticks since boot. With the number it is unique."""
    with open(f"/proc/{pid}/stat", "rb") as f:
        return int(f.read().rsplit(b")", 1)[1].split()[19])


def write_once(path: Path, data: dict) -> None:
    """A new private file that is there completely or not at all."""
    part = path.with_name(f".{path.name}.{os.getpid()}")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.link(part, path)
    finally:
        os.unlink(part)


def _boot() -> str:
    with open("/proc/sys/kernel/random/boot_id") as f:
        return f.read().strip()


BOOT = _boot()


def own_scope(order_id: str) -> str:
    """Move this process into a cgroup of its own, so that ending the session also
    ends what it started. The path, or "" where the person has no systemd."""
    name = f"taos-session-{order_id}.scope"
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    call = ["/usr/bin/busctl", "--user", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
            "org.freedesktop.systemd1.Manager", "StartTransientUnit", "ssa(sv)a(sa(sv))", name, "fail", "2",
            "PIDs", "au", "1", str(os.getpid()), "CollectMode", "s", "inactive-or-failed", "0"]
    try:
        subprocess.run(call, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=_SCOPE_S,
                       check=True, env={"XDG_RUNTIME_DIR": runtime, "PATH": "/usr/bin:/bin"})
        until = time.monotonic() + _SCOPE_S
        while time.monotonic() < until:  # it is moved a moment after the answer
            with open("/proc/self/cgroup") as f:
                path = f.read().strip().rpartition("0::")[2]
            if path.endswith("/" + name):
                return path
            time.sleep(0.005)
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def _below(root: Root, path: str) -> str:
    """``path`` as the device names it, or Refused if it is not inside the root."""
    if path == root.path:
        return ""
    if not path.startswith(root.path + "/"):
        raise Refused("outside of the root")
    return path[len(root.path) + 1:]


def _trust_state(place: Place, root: Root, folder: Folder, made: tuple[int, int] | None) -> tuple[str, str]:
    """(state, the folder a yes would cover). States: known, new, ask, computer."""
    try:
        projects = claude_trust.known(place.home)
        name = claude_trust.trust_name(place.home, folder.path)
        in_git = os.path.lexists(os.path.join(name, ".git"))
        at = name
        while True:
            if projects.get(at):
                return "known", at
            if in_git or at == "/":
                break
            at = os.path.dirname(at)
        # Trust covers ``name``. If that is more than the new folder, it is no new folder.
        if name == folder.path and folder.is_new(made, place.home):
            return "new", name
        if any(r == name or r.startswith(name + "/") for r in place.roots.values()):
            return "computer", name
        with root.open(_below(root, name)) as top:
            return ("computer" if top.may_trust(projects) else "ask"), name
    except (claude_trust.NotWritten, Refused, OSError, ValueError):
        return "computer", folder.path


def look(place: Place, root_id: str, path: str, made: tuple[int, int] | None) -> dict:
    """What the device has to know before it asks for a PIN."""
    if root_id not in place.roots:
        raise Refused("no such root")
    with Root(place.roots[root_id]) as root, root.open(path) as folder:
        state, name = _trust_state(place, root, folder, made)
        try:
            return {"trust": state, "folder": _below(root, name)}
        except Refused:  # a folder outside of what the device may see
            return {"trust": state, "folder": None}


def _take(pending: Path, order_id: str) -> dict:
    """Read the order and use it up."""
    if not _ID.fullmatch(order_id):
        raise NotStarted("not an id")
    mine = pending / f"{order_id}.{os.getpid()}"
    try:
        os.rename(pending / order_id, mine)
        try:
            order = read_private(mine)
        finally:
            os.unlink(mine)
    except (OSError, ValueError) as exc:
        raise NotStarted("no such order") from exc
    return order


def _program(place: Place, tool: str, mode_id: str) -> tuple[str, tuple[str, ...]]:
    harness = HARNESSES.get(tool)
    modes = {m.id: m for m in harness.modes} if harness else {}
    if mode_id not in modes:
        raise NotStarted("this tool or mode is not offered")
    for version in reversed(harness.tested):
        path = os.path.join(place.home, harness.program.format(version=version))
        try:
            info = os.lstat(path)
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_mode & 0o100 and os.path.realpath(path) == path:
            return path, modes[mode_id].command
    raise NotStarted("no tested version is installed")


def _enter(place: Place, order: dict) -> str:
    """Go into the folder. Returns how its trust stands."""
    if order["root"] not in place.roots:
        raise NotStarted("no such root")
    made = tuple(order["made"]) if order.get("made") else None
    with Root(place.roots[order["root"]]) as root, root.open(order["path"]) as folder:
        state, name = _trust_state(place, root, folder, made)
        yes = order.get("trust") is True and state == "ask" and order.get("trusts") == _below(root, name)
        if state == "new" or yes:
            try:
                if not folder.still_there():
                    raise NotStarted("the folder was changed meanwhile")
                claude_trust.trust(place.home, name)
                state = "stored"
            except claude_trust.NotWritten:
                state = "computer"
        elif state == "ask":
            state = "computer"
        if not folder.still_there():
            raise NotStarted("the folder was changed meanwhile")
        os.fchdir(folder.fd)
        return state


def _note(runs: Path, order_id: str, order: dict) -> None:
    """Who we are, before anything else: from here on the session can be found and
    ended. The tool keeps this process number."""
    pid = os.getpid()
    note = {"id": order_id, "pid": pid, "start": started_at(pid), "boot": BOOT, "scope": own_scope(order_id), "at": int(time.time()),
            **{k: order.get(k) for k in ("tool", "mode", "device", "device_name")}}
    try:
        runs.mkdir(mode=0o700, exist_ok=True)
        write_once(runs / order_id, note)
    except OSError as exc:
        raise NotStarted("it could not be noted") from exc


def main(order_id: str, *, fixed: Path = FIXED, pending: Path | None = None, owner: int = 0) -> None:
    place = Place.read(fixed, owner=owner)
    pending = pending or PENDING.expanduser()
    order = _take(pending, order_id)
    try:
        _note(pending.parent / "runs", order_id, order)
        try:
            program, args = _program(place, order["tool"], order["mode"])
            state = _enter(place, order)
        except (Refused, KeyError, TypeError, OSError) as exc:
            raise NotStarted("the folder cannot be used") from exc
    except NotStarted as exc:
        write_once(pending / f"{order_id}.done", {"error": str(exc)})
        raise
    write_once(pending / f"{order_id}.done", {"trust": state})
    env = {"HOME": place.home, "PATH": f"{place.home}/.local/bin:/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
           "TERM": os.environ.get("TERM", "xterm-256color"), "PWD": os.getcwd()}
    for sig in (signal.SIGPIPE, signal.SIGXFSZ):  # Python ignores them, and the tool would inherit that
        signal.signal(sig, signal.SIG_DFL)
    os.execve(program, [HARNESSES[order["tool"]].runs_as, *args], env)


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) == 2 else "")
    except NotStarted as exc:
        raise SystemExit(f"taOS could not start this session: {exc}") from exc
