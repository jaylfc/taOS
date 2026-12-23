"""Carries out the orders for one place, through the person's own tuiui.

``accept`` is the only way in and checks each order itself. What it answers is a
claim of this place; the controller shows it, it decides nothing by it.

A start leaves a private file with the order, and tuiui is asked to run our own
program with nothing but the id. If the file is still there when tuiui is done,
nobody used it: it is taken back and the start has failed for certain.

The sessions run as the same user as this service and can change its files or
stop it. That cannot be prevented here. But a damaged file must neither keep a
session from being ended nor lead to the answer "ended" when that is not certain.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import logging
import os
import re
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from tinyagentos.coding_start.catalogue import HARNESSES, mode_of
from tinyagentos.coding_start.folders import Refused, Root
from tinyagentos.coding_start.launch import BOOT, Place, look, started_at, write_once
from tinyagentos.coding_start.orders import MAX_AGE_S, Book, Limits, NotAccepted, read_order, read_private

logger = logging.getLogger(__name__)

MAX_RUNNING = 5
UNUSED_S = 30 * 60  # without checks and never used: ended
_AT_THE_START_S = 60  # the tool asks the terminal things by itself then
QUIET_S = 10 * 60  # ... and nothing on the screen for so long
_BECOME_S = 5.0
_MADE_FOR_S = 600  # so long a folder made here counts as the new one of this order
_ID = re.compile(r"[0-9a-f]{32}")
_SCOPE = re.compile(r"taos-session-([0-9a-f]{32})\.scope")
_MAX_PID = 2**22
_CGROUPS = Path("/sys/fs/cgroup")


def _is_run(run: dict, run_id: str) -> bool:
    return (run.get("id") == run_id and all(type(run.get(k)) is int and run[k] > 0 for k in ("pid", "start", "at"))
            and 1 < run["pid"] <= _MAX_PID and run["pid"] != os.getpid()
            and all(isinstance(run.get(k), str) for k in ("boot", "scope", "tool", "mode", "device")))


def _is_ours(run: dict) -> bool:
    """A note can name any process. Only one of this person is a session."""
    try:
        return os.stat(f"/proc/{run['pid']}").st_uid == os.getuid()
    except OSError:
        return True  # it is gone, so nothing will be ended


def run_alive(run: dict) -> bool:
    if run["boot"] != BOOT:
        return False
    try:
        with open(f"/proc/{run['pid']}/stat", "rb") as f:
            state = f.read().rsplit(b")", 1)[1].split()[0]
        return state != b"Z" and started_at(run["pid"]) == run["start"]
    except (OSError, IndexError, ValueError):
        return False


def _scope(run: dict) -> Path | None:
    """The cgroup of this session, if it has one of its own and it still exists."""
    path = run.get("scope") or ""
    if not path.endswith(f"/taos-session-{run['id']}.scope") or ".." in path.split("/"):
        return None
    folder = _CGROUPS / path.lstrip("/")
    return folder if run["boot"] == BOOT and folder.is_dir() else None


def _populated(folder: Path) -> bool:
    try:
        return "populated 1" in (folder / "cgroup.events").read_text()
    except OSError:
        return False  # gone with its last program


def _left(run: dict) -> bool:
    """Something of this session still runs in its cgroup."""
    scope = _scope(run)
    return scope is not None and _populated(scope)


def person_scopes() -> dict[str, str]:
    """The cgroups of sessions in which something runs, by the id of the session.
    No session can take its own away, whatever it does to the notes."""
    top = _CGROUPS / f"user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service"
    if not top.is_dir():
        return {}
    found = {}
    for folder in (top, *(f for f in top.iterdir() if f.name.endswith(".slice"))):
        for scope in folder.iterdir():
            name = _SCOPE.fullmatch(scope.name)
            if name and _populated(scope):
                found[name[1]] = f"/{scope.relative_to(_CGROUPS)}"
    return found


def terminal_times(run: dict) -> tuple[float, float] | None:
    """(last input, last output) at the program's terminal, in steps of 8 s."""
    try:
        info = os.stat(f"/proc/{run['pid']}/fd/0")
    except OSError:
        return None
    return (info.st_atime, info.st_mtime) if run_alive(run) else None


def _became(run: dict) -> bool:
    """The start program, which has the order's id as an argument, is gone from
    this process. The tool may go on as any program it likes."""
    try:
        with open(f"/proc/{run['pid']}/cmdline", "rb") as f:
            words = f.read().split(b"\0")
            return words != [b""] and run["id"].encode() not in words
    except OSError:
        return False


def _wait(seconds: float, done: Callable[[], bool]) -> bool:
    until = time.monotonic() + seconds
    while not done():
        if time.monotonic() >= until:
            return False
        time.sleep(0.05)
    return True


def end_runs(runs: list[dict], *, grace_s: float = 5.0) -> list[bool]:
    """End these sessions and everything in their cgroups. For each: is it gone?
    All get the signal before the first wait, and trouble with one holds up no other."""
    handles = {}
    for n, run in enumerate(runs):
        try:
            handles[n] = os.pidfd_open(run["pid"])
        except (OSError, OverflowError, ValueError):
            pass

    def send(sig: int) -> None:
        for n, fd in handles.items():
            try:
                # Checked after opening: the handle stays with the process that was checked.
                if run_alive(runs[n]):
                    signal.pidfd_send_signal(fd, sig)
            except OSError:
                pass

    def gone() -> bool:
        return not any(run_alive(run) for run in runs)

    try:
        send(signal.SIGHUP)
        send(signal.SIGTERM)
        if not _wait(grace_s, gone):
            send(signal.SIGKILL)
            _wait(grace_s, gone)
    finally:
        for fd in handles.values():
            os.close(fd)
    for run in runs:
        scope = _scope(run)
        if scope is not None and _populated(scope):
            try:
                (scope / "cgroup.kill").write_text("1")
            except OSError:
                pass
    _wait(grace_s, lambda: gone() and not any(_left(run) for run in runs))
    return [not run_alive(run) and not _left(run) for run in runs]


class Service:
    def __init__(self, place: Place, state: Path, limits: Limits, *, place_id: str, owner: str,
                 verify: Callable[[bytes, str], bool], tuiui: str, launcher: list[str],
                 scopes: Callable[[], dict[str, str]] = person_scopes, launch_s: float = 30.0, done_s: float = 10.0):
        self._place = place
        self._place_id, self._owner, self._verify = place_id, owner, verify
        self.place_home = Path(place.home)
        self._pending = state / "pending"
        self._runs = state / "runs"
        for folder in (state, self._pending, self._runs):
            try:
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            except OSError as exc:  # ending must work all the same
                logger.error("%s cannot be used: %s", folder, exc)
        self._scopes = scopes
        self._book = Book(state / "book.json", limits)
        self._tuiui, self._launcher = tuiui, launcher
        self._launch_s, self._done_s = launch_s, done_s
        self._made: dict[tuple[str, str], tuple[tuple[int, int], float]] = {}
        self._starting = threading.Lock()  # one start after the other; ending never waits for it
        self._guard = threading.Lock()  # for the fields below, held only for a moment
        self._known: dict[str, dict] = {}  # by id; the files are for a restart of this service
        self._on_their_way: set[str] = set()
        self._stopped: set[str] = set()  # to be ended as soon as their start is through
        self._ended_until = 0  # starts ordered up to here were meant to be ended too

    # -- what runs -----------------------------------------------------------

    def _look(self) -> tuple[set[str], bool]:
        """Take over the notes and the cgroups. The ids of notes that say nothing and
        that we do not know either, and whether we could look everywhere."""
        unread, sure, names, scopes = set(), True, [], {}
        try:
            names = [name for name in os.listdir(self._runs) if _ID.fullmatch(name)]
        except OSError:
            sure = False
        try:
            scopes = self._scopes()
        except OSError:
            sure = False
        for name in names:
            with self._guard:
                run = self._known.get(name)
            if run is None or not run["pid"]:  # only its cgroup so far: the note comes a moment later
                try:
                    note = read_private(self._runs / name)
                    if not _is_run(note, name) or not _is_ours(note):
                        raise ValueError("looks different")
                except (OSError, ValueError):
                    if run is None and name not in scopes and not self._forget(name, None):
                        unread.add(name)
                    if run is None:
                        continue
                else:
                    with self._guard:
                        if self._known.get(name) is run:
                            self._known[name] = {**note, "scope": run["scope"]} if run else note
                        run = self._known.get(name, note)
            if not run_alive(run) and not _left(run) and name not in scopes:
                self._forget(name, run)
        with self._guard:
            for name, scope in scopes.items():
                run = self._known.get(name)
                if run is None:  # its note is gone or spoiled: only the cgroup is known
                    self._known[name] = {"id": name, "pid": 0, "start": 0, "boot": BOOT, "scope": scope, "at": int(time.time()),
                                         "tool": "", "mode": "", "device": ""}
                elif run["scope"] != scope or run["boot"] != BOOT:  # it is in a cgroup of now, whatever its note says
                    self._known[name] = {**run, "boot": BOOT, "scope": scope}
        return unread, sure

    def _forget(self, name: str, run: dict | None) -> bool:
        """Drop the note of a session that ended, after a day, and one that cannot
        be read if it is from before the machine started."""
        note = self._runs / name
        try:
            keep_from = time.time() - (86400 if run else time.clock_gettime(time.CLOCK_BOOTTIME))
            if note.lstat().st_mtime >= keep_from:
                return False
            note.unlink()
        except OSError:
            return False
        with self._guard:
            self._known.pop(name, None)
        return True

    def _all(self) -> list[dict]:
        with self._guard:
            return sorted(self._known.values(), key=lambda r: r["at"])

    def runs(self) -> list[dict]:
        """The sessions started here that still run, oldest first."""
        self._look()
        return [run for run in self._all() if run_alive(run) or _left(run)]

    def last_scope(self, run_id: str) -> str:
        with self._guard:
            return self._known.get(run_id, {}).get("scope", "")

    # -- orders --------------------------------------------------------------

    def accept(self, body: str, signature: str) -> dict:
        """Check one order and carry it out. NotAccepted if it may not be used."""
        order = read_order(body, signature, verify=self._verify, place=self._place_id, owner=self._owner, now=time.time())
        kind = order["kind"]
        if kind in ("end", "end-all"):
            # Ended first and noted afterwards: a session could have spoiled the
            # book, and ending twice does no harm.
            got = self._end(order["run"]) if kind == "end" else self._end_all(order["issued"])
            try:
                self._book.claim(order, time.time(), wait_s=0)
            except NotAccepted as exc:
                logger.warning("ended without a note in the book: %s", exc)
            return got
        try:
            if kind == "start":
                return self._start(order)
            self._book.claim(order, time.time())
            if kind == "folders":
                return self._folders(order)
            if kind == "make-folder":
                return self._make(order)
            return self._tools()
        except Refused as exc:
            return {"result": "failed", "error": str(exc)} if kind == "start" else {"error": str(exc)}

    def _root(self, order: dict) -> str:
        if order["root"] not in self._place.roots:
            raise Refused("no such root")
        return self._place.roots[order["root"]]

    def _made_id(self, root: str, path: str) -> tuple[int, int] | None:
        made, when = self._made.get((root, path), (None, 0.0))
        return made if time.monotonic() - when < _MADE_FOR_S else None

    def _trust(self, order: dict, path: str) -> dict:
        got = look(self._place, order["root"], path, self._made_id(order["root"], path))
        return {"trust": got["trust"], "trusts": got["folder"]}

    def _folders(self, order: dict) -> dict:
        with Root(self._root(order)) as root:
            names, more = root.list(order["path"])
        return {"folders": names, "more": more, **self._trust(order, order["path"])}

    def _make(self, order: dict) -> dict:
        with Root(self._root(order)) as root:
            made = root.make(order["path"], order["name"])
        path = f"{order['path']}/{order['name']}".lstrip("/")
        self._made[(order["root"], path)] = (made, time.monotonic())
        return {"path": path, **self._trust(order, path)}

    def _tools(self) -> dict:
        found = []
        for h in HARNESSES.values():
            version = next((v for v in reversed(h.tested)
                            if (self.place_home / h.program.format(version=v)).is_file()), "")
            modes = [{"id": m.id, "name": m.name, "detail": m.detail, "risky": m.needs_pin} for m in h.modes] if version else []
            found.append({"id": h.id, "name": h.name, "version": version, "modes": modes})
        return {"tools": found}

    # -- starting ------------------------------------------------------------

    def _start(self, order: dict) -> dict:
        order_id = order["id"]
        with self._guard:
            if order["issued"] <= self._ended_until:
                raise NotAccepted("ordered before everything was ended")
            self._on_their_way.add(order_id)
        try:
            with self._starting:
                with self._guard:
                    if order_id in self._stopped:
                        return {"result": "failed", "error": "stopped before it started"}
                # Claimed in here, so that the limits hold for orders at the same time.
                self._book.claim(order, time.time())
                if time.time() - order["issued"] > MAX_AGE_S:
                    return {"result": "failed", "error": "it waited too long behind other starts"}
                got = self._launch(order)
                with self._guard:
                    stopped = order_id in self._stopped
                return self._end(order_id) if stopped and got["result"] != "failed" else got
        finally:
            with self._guard:
                self._on_their_way.discard(order_id)
                self._stopped.discard(order_id)

    def _launch(self, order: dict) -> dict:
        if len(self.runs()) >= MAX_RUNNING:
            return {"result": "failed", "error": "five sessions started from devices are running"}
        with Root(self._root(order)) as root, root.open(order["path"]):
            pass  # a clear answer now; the start program opens it again
        order_id = order["id"]
        waiting = self._pending / order_id
        try:
            write_once(waiting, {**{k: order[k] for k in ("root", "path", "tool", "mode", "trust", "trusts", "device", "device_name")},
                                 "made": self._made_id(order["root"], order["path"])})
        except OSError:
            return {"result": "failed", "error": "it could not be noted"}
        try:
            code = subprocess.run(
                [self._tuiui, "launch", "--json", "--cwd", self._place.home, "--name", f"{order['tool']}-{order_id[-6:]}",
                 *self._launcher, order_id],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self._launch_s).returncode
        except (OSError, subprocess.TimeoutExpired):
            code = None
        done = self._done(order_id, self._done_s if code == 0 else 0)
        try:
            waiting.unlink()  # still there: nobody took it, and now nobody can
            return {"result": "failed", "error": "tuiui did not start it"}
        except FileNotFoundError:
            pass
        except OSError:
            return {"result": "unknown", "run": order_id}
        done = done or self._done(order_id, self._done_s)
        self._look()
        with self._guard:
            run = self._known.get(order_id)
        if done and "error" in done:
            return {"result": "failed", "error": str(done["error"])[:200]}
        if done is None or run is None:
            return {"result": "unknown", "run": order_id}
        _wait(_BECOME_S, lambda: _became(run) or not run_alive(run))
        time.sleep(0.3)  # a tool that cannot run ends right away
        if not run_alive(run):
            return {"result": "failed", "error": "the tool ended at once"}
        if not _became(run):
            return {"result": "unknown", "run": order_id}
        mode = mode_of(order["tool"], order["mode"])
        waits = done.get("trust") not in ("known", "stored") or (mode.needs_pin and not self._confirmed(order["tool"]))
        logger.info("session started from a device: %s, %s, %s", order["device_name"], order["tool"], order["mode"])
        return {"result": "at-computer" if waits else "started", "run": order_id, "pid": run["pid"]}

    def _done(self, order_id: str, seconds: float) -> dict | None:
        """What the start program left behind about its order."""
        file = self._pending / f"{order_id}.done"
        found: list[dict] = []

        def there() -> bool:
            try:
                found.append(read_private(file))
                file.unlink(missing_ok=True)
            except (OSError, ValueError):
                return bool(found)
            return True

        _wait(seconds, there)
        return found[0] if found else None

    def _confirmed(self, tool: str) -> bool:
        """The tool's own one-time question before it runs without checks."""
        if tool != "claude-code":
            return False
        try:
            return read_private(self.place_home / ".claude/settings.json").get("skipDangerousModePermissionPrompt") is True
        except (OSError, ValueError):
            return False

    # -- ending --------------------------------------------------------------

    def _take_back(self, order_id: str) -> bool:
        """False if it cannot be said that nobody will use this waiting order."""
        try:
            (self._pending / order_id).unlink(missing_ok=True)
        except OSError:
            return False
        return True

    @staticmethod
    def _ended(run: dict) -> dict:
        got = {"result": "ended"}
        if not run["scope"] and run["boot"] == BOOT:
            got["others_may_run"] = True  # programs the session started and left behind
        return got

    def _end(self, run_id: str) -> dict:
        with self._guard:
            coming = run_id in self._on_their_way
            if coming:
                self._stopped.add(run_id)
        back = self._take_back(run_id)
        unread, sure = self._look()
        with self._guard:
            run = self._known.get(run_id)
        if run is not None:
            return self._ended(run) if end_runs([run])[0] else {"result": "still-running"}
        if coming:
            return {"result": "still-running"}  # its start ends it; asked again we know
        return {"result": "unknown" if run_id in unread or not (back and sure) else "not-ours"}

    def _end_all(self, issued: int) -> dict:
        with self._guard:  # from here on nothing that was ordered before gets through
            self._ended_until = max(self._ended_until, issued)
            coming = set(self._on_their_way)
            self._stopped |= coming
        try:
            waiting = [name for name in os.listdir(self._pending) if _ID.fullmatch(name)]
        except OSError:
            waiting = None
        back = waiting is not None and all([self._take_back(name) for name in waiting])
        unread, sure = self._look()
        runs = [run for run in self._all() if run_alive(run) or _left(run)]
        ended = [run for run, gone in zip(runs, end_runs(runs)) if gone]
        with self._guard:
            coming &= self._on_their_way
        if len(ended) < len(runs) or coming:
            return {"result": "still-running", "count": len(ended)}
        if unread or not (back and sure):
            return {"result": "unknown", "count": len(ended)}
        others = any("others_may_run" in self._ended(run) for run in ended)
        return {"result": "ended", "count": len(ended), **({"others_may_run": True} if others else {})}

    def end_unused(self, now: float | None = None) -> list[str]:
        """End sessions without checks that nobody has used in their first half hour:
        no input, and nothing new on the screen for ten minutes. In doubt it stays."""
        now = time.time() if now is None else now
        ended = []
        for run in self.runs():
            mode = mode_of(run["tool"], run["mode"])
            if (mode is None or mode.needs_pin) and now - run["at"] >= UNUSED_S:
                times = terminal_times(run)
                if times and times[0] <= run["at"] + _AT_THE_START_S and times[1] <= now - QUIET_S and end_runs([run])[0]:
                    ended.append(run["id"])
        return ended
