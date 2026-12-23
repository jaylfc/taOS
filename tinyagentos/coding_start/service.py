"""Carries out the orders for one place, through the person's own tuiui.

``take`` is the only way in and checks each order itself; ``carry_out`` does what
it says. Between the two an order may wait, and an End must not overtake the start
it is for: ``take`` notes the start, in the order in which they came. What is
answered is a claim of this place; the controller shows it, it decides nothing by it.

A start leaves a private file with the order, and tuiui is asked to run our own
program with nothing but the id. If the file is still there when tuiui is done,
nobody used it: it is taken back and the start has failed for certain.

The sessions run as the same user as this service and can change its files or
stop it. That cannot be prevented here. But a damaged file must neither keep a
session from being ended nor lead to the answer "ended" when that is not certain.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import json
import logging
import os
import select
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from tinyagentos.coding_start.catalogue import HARNESSES
from tinyagentos.coding_start.folders import Refused, Root
from tinyagentos.coding_start.launch import BOOT, Place, look, write_once
from tinyagentos.coding_start.orders import MAX_AGE_S, Book, Limits, NotAccepted, read_order, read_private
from tinyagentos.coding_start.runs import (
    became, end_runs, is_ours, is_run, left_over, person_scopes, run_alive, terminal_times, unchecked, wait_for,
)

logger = logging.getLogger(__name__)

MAX_RUNNING = 5
UNUSED_S = 30 * 60  # without checks and never used: ended
_AT_THE_START_S = 60  # the tool asks the terminal things by itself then
QUIET_S = 10 * 60  # ... and nothing on the screen for so long
_BECOME_S = 5.0
_WAKE_S = 10.0
_MOST_SAID = 4096
_MADE_FOR_S = 600  # so long a folder made here counts as the new one of this order
_ID = re.compile(r"[0-9a-f]{32}")


def wake_tuiui(tuiui: str, home: str) -> None:
    """Start tuiui's own server, which ``tuiui launch`` does not do. ``tuiui start``
    makes only one, however often it is asked. It opens the person's saved seats too:
    ask ``opens_seats`` first. The server stays behind in this unit of the
    person's systemd, not in ours: it holds their terminals too."""
    env = {"HOME": home, "PATH": f"{home}/.local/bin:/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "TERM": "xterm-256color",
           "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"}
    try:
        subprocess.run(["/usr/bin/systemd-run", "--user", "--quiet", "--collect", f"--unit=taos-tuiui-{os.urandom(4).hex()}",
                        "--property=KillMode=process", *(f"--setenv={k}={v}" for k, v in env.items()), tuiui, "start", "--json"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, env=env, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.error("tuiui's server could not be started: %s", type(exc).__name__)


def opens_seats(tuiui: str) -> bool:
    """Would starting tuiui open sessions the person has saved, perhaps ones without
    checks? A careful start asks for no PIN, so it must not. In doubt: yes."""
    try:
        got = subprocess.run([tuiui, "seat", "list", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=10)
        seats = json.loads(got.stdout)
        return got.returncode != 0 or any(seat["enabled"] is not False for seat in seats)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, RecursionError):
        return True


class Service:
    def __init__(self, place: Place, state: Path, limits: Limits, *, place_id: str, owner: str,
                 verify: Callable[[bytes, str], bool], tuiui: str, launcher: list[str],
                 scopes: Callable[[], tuple[dict[str, str], bool]] = person_scopes, launch_s: float = 30.0, done_s: float = 10.0,
                 wake: Callable[[str, str], None] = wake_tuiui):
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
        self._launch_s, self._done_s, self._wake = launch_s, done_s, wake
        self.alone: Callable[[], bool] = lambda: True  # if not, another program may know of a start that we do not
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
            scopes, everywhere = self._scopes()
            sure = sure and everywhere
        except OSError:
            sure = False
        for name in names:
            with self._guard:
                run = self._known.get(name)
            if run is None or not run["pid"]:  # only its cgroup so far: the note comes a moment later
                try:
                    note = read_private(self._runs / name)
                    if not is_run(note, name) or not is_ours(note):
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
            if not run_alive(run) and not left_over(run) and name not in scopes:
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
        return [run for run in self._all() if run_alive(run) or left_over(run)]

    def last_scope(self, run_id: str) -> str:
        with self._guard:
            return self._known.get(run_id, {}).get("scope", "")

    # -- orders --------------------------------------------------------------

    def take(self, body: str, signature: str) -> dict:
        """Check one order. NotAccepted if it may not be used. A start is on its way
        from here on, and has to be given to ``carry_out``."""
        order = read_order(body, signature, verify=self._verify, place=self._place_id, owner=self._owner, now=time.time())
        if order["kind"] == "start":
            with self._guard:
                self._on_their_way.add(order["id"])
        return order

    def accept(self, body: str, signature: str) -> dict:
        return self.carry_out(self.take(body, signature))

    def carry_out(self, order: dict) -> dict:
        """NotAccepted if it was used before or the hour is full."""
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
        try:
            with self._starting:
                with self._guard:
                    if order_id in self._stopped:
                        return {"result": "failed", "error": "stopped before it started"}
                    if order["issued"] <= self._ended_until:
                        raise NotAccepted("ordered before everything was ended")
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
        code, asleep = self._ask_tuiui(order)
        seats = asleep and opens_seats(self._tuiui)
        if asleep and not seats:  # nobody has opened it since the machine started
            self._wake(self._tuiui, self._place.home)
            until = time.monotonic() + _WAKE_S
            while asleep and time.monotonic() < until:
                time.sleep(0.2)
                code, asleep = self._ask_tuiui(order)
        done = self._done(order_id, self._done_s if code == 0 else 0)
        try:
            waiting.unlink()  # still there: nobody took it, and now nobody can
            return {"result": "failed", "error": "tuiui is not running there, start it on that computer first" if seats
                    else "tuiui did not start it"}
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
        wait_for(_BECOME_S, lambda: became(run) or not run_alive(run))
        time.sleep(0.3)  # a tool that cannot run ends right away
        if not run_alive(run):
            return {"result": "failed", "error": "the tool ended at once"}
        if not became(run):
            return {"result": "unknown", "run": order_id}
        waits = done.get("trust") not in ("known", "stored")
        logger.info("session started from a device: %s, %s, %s", order["device_name"], order["tool"], order["mode"])
        return {"result": "at-computer" if waits else "started", "run": order_id, "pid": run["pid"]}

    def _ask_tuiui(self, order: dict) -> tuple[int | None, bool]:
        """Its exit code, and whether it did nothing because its server does not run."""
        try:
            asked = subprocess.Popen(
                [self._tuiui, "launch", "--json", "--cwd", self._place.home, "--name", f"{order['tool']}-{order['id'][-6:]}",
                 *self._launcher, order["id"]],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except OSError:
            return None, False
        until, said = time.monotonic() + self._launch_s, b""
        with asked.stderr as errors:
            try:
                os.set_blocking(errors.fileno(), False)
                while True:  # only the beginning is kept, however much it says
                    over = asked.poll() is not None
                    select.select([errors], [], [], 0.05)
                    part = errors.read(65536)
                    said += (part or b"")[:_MOST_SAID - len(said)]
                    if over and not part:
                        break
                    if time.monotonic() >= until:
                        return None, False
                    if part == b"":  # closed, but it still runs
                        time.sleep(0.02)
            finally:
                if asked.poll() is None:
                    asked.kill()
                    asked.wait()
        return asked.returncode, asked.returncode != 0 and b"no daemon running" in said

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

        wait_for(seconds, there)
        return found[0] if found else None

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
        return {"result": "unknown" if run_id in unread or not (back and sure and self.alone()) else "not-ours"}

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
        runs = [run for run in self._all() if run_alive(run) or left_over(run)]
        ended = [run for run, gone in zip(runs, end_runs(runs)) if gone]
        with self._guard:
            coming &= self._on_their_way
        if len(ended) < len(runs) or coming:
            return {"result": "still-running", "count": len(ended)}
        if unread or not (back and sure and self.alone()):
            return {"result": "unknown", "count": len(ended)}
        others = any("others_may_run" in self._ended(run) for run in ended)
        return {"result": "ended", "count": len(ended), **({"others_may_run": True} if others else {})}

    def end_everything(self) -> tuple[list[str], str]:
        """Without an order. The ids of what ran and is gone, and the word for all
        of it: ``ended``, ``still-running`` (also a start on its way) or ``unknown``."""
        ran = [run["id"] for run in self.runs()]
        with self._guard:
            issued = self._ended_until  # an order for a later start stays good
        got = self._end_all(issued)
        left = {run["id"] for run in self.runs()}
        return [i for i in ran if i not in left], "still-running" if left else got["result"]

    def nothing_left(self) -> bool:
        """Certain that nothing runs and no start is on its way. Ends nothing."""
        with self._guard:
            if self._on_their_way:
                return False
        return not self.runs() and self.end_everything()[1] == "ended"

    def end_unchecked(self) -> tuple[list[str], bool]:
        """Without an order: the sessions without checks, and those of which only
        the cgroup is known. The ids of those that are gone, and whether all are."""
        unread, sure = self._look()
        runs = [run for run in self.runs() if unchecked(run)]
        gone = [run["id"] for run, ended in zip(runs, end_runs(runs)) if ended]
        return gone, len(gone) == len(runs) and sure and not unread

    def end_unused(self, now: float | None = None) -> list[str]:
        """End sessions without checks that nobody has used in their first half hour:
        no input, and nothing new on the screen for ten minutes. In doubt it stays."""
        now = time.time() if now is None else now
        ended = []
        for run in self.runs():
            if unchecked(run) and now - run["at"] >= UNUSED_S:
                times = terminal_times(run)
                if times and times[0] <= run["at"] + _AT_THE_START_S and times[1] <= now - QUIET_S and end_runs([run])[0]:
                    ended.append(run["id"])
        return ended
