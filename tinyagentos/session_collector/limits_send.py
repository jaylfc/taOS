"""The collector's side of AI limits: the readings folder, the message field,
and setting up or taking away when the controller says so.

Nothing here raises into the sending of the session list."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import stat
import time
from pathlib import Path

from tinyagentos.session_collector.limits_setup import set_up, state_folder, take_away

logger = logging.getLogger(__name__)

_NAME = re.compile(r"(claude|antigravity)-[0-9a-f]{16}\.json")
_KEPT_S = 8 * 86400
_SAME_RESET_S = 300
_MOST_BYTES = 8192
_MOST_FILES = 500
_MOST_ENTRIES = 16  # what the controller reads of one message
_MOST_AHEAD_S = 8 * 86400  # the controller's bound: a later reset is not taken
#: path -> ((mtime, size, inode), what was read), so a file is parsed once
_parsed: dict[Path, tuple[tuple, list | None]] = {}


def _load(path: Path) -> list[tuple[str, str, float, float]] | None:
    """(bucket, kind, used, resets_at) of one reading; None: not understood."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            data = json.loads(handle.read(_MOST_BYTES))
        out = []
        for w in data["windows"]:
            bucket, kind, used, reset = w["bucket"], w["kind"], w["used"], w["resets_at"]
            if bucket in ("main", "gemini", "other") and kind in ("5h", "week") \
                    and all(type(v) in (int, float) and math.isfinite(v) for v in (used, reset)):
                out.append((bucket, kind, used, reset))
        return out
    except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return None


def _kept(readings: list, now: float) -> list:
    """The ``(used, resets_at)`` of one window that can still count, the newest
    reset first: the controller's own rule, so it gets the readings and not an
    answer made from them. Expired ones only count when nothing is running."""
    readings = [r for r in readings if r[1] > now] or readings
    newest = max((r[1] for r in readings), default=0)
    out: list = []
    for used, reset in sorted(readings, key=lambda r: (-r[1], -r[0])):
        if reset >= newest - _SAME_RESET_S and (not out or used > out[-1][0]):
            out.append((used, reset))
    return out


def _entry(tool: str, bucket: str, windows: dict) -> dict:
    return {"tool": tool, "bucket": bucket, "windows": [
        {"kind": k, "used": windows[k][0], "resets_at": windows[k][1]}
        for k in ("5h", "week") if k in windows]}


def _of_plan(sessions: list, now: float) -> tuple[list[dict], list[dict]]:
    """The sessions of one plan -> (every reading that still counts, the short
    form for when those do not fit), each a list of ``{kind: reading}``.

    A 5h reading whose session named no week is never given one: the controller
    would leave it out together with a week it never had."""
    week = max((s["week"][1] for s in sessions if "week" in s), default=None)
    current = [s for s in sessions  # not from before the week rolled over: its 5h too
               if "week" not in s or s["week"][1] >= week - _SAME_RESET_S]
    weeks = _kept([s["week"] for s in current if "week" in s], now)
    alone = _kept([s["5h"] for s in current if "5h" in s and "week" not in s], now)
    dated = _kept([s["5h"] for s in current if "5h" in s and "week" in s], now)
    dated = [d for d in dated if not any(a[0] >= d[0] and a[1] >= d[1] for a in alone)]
    full = [{"5h": d, "week": weeks[0]} for d in dated]
    full += [{"5h": a} for a in alone]
    full.sort(key=lambda e: (-e["5h"][1], "week" not in e))
    full += [{"week": w} for w in weeks[1 if dated else 0:]]

    def most(found: list) -> tuple:  # never more left than the readings say
        return max(r[0] for r in found), max(r[1] for r in found)

    fives = [e["5h"] for e in full if "5h" in e]
    short = {}
    if fives:
        short["5h"] = most(fives)
    if weeks:
        short["week"] = most(weeks)
    if not (alone and weeks):
        return full, [short]
    if not dated:
        return full, [{"5h": short["5h"]}, {"week": short["week"]}]
    # Kept apart: the controller leaves the tagged one out with its week.
    return full, [{"5h": most(dated), "week": short["week"]}, {"5h": most(alone)}]


def _entries(found: dict, now: float) -> list[dict]:
    """``{(tool, bucket): [session, ...]}`` -> the field. Nearly always one
    entry a plan; more only where several readings still count."""
    plans = [(plan, *_of_plan(sessions, now)) for plan, sessions in sorted(found.items())]
    # Every plan has its place; what is left goes to the plans with more.
    room = _MOST_ENTRIES - sum(len(short) for _, _, short in plans)
    firsts, rest = [], []
    for plan, full, short in plans:
        more = len(full) - len(short)
        if more > room:
            full, more = short, 0
        room -= more
        firsts.append(_entry(*plan, full[0]))
        rest += [_entry(*plan, one) for one in full[1:]]
    return firsts + rest


def _cached(path: Path) -> list[tuple[str, str, float, float]] | None:
    try:
        info = path.lstat()
    except OSError:
        return None
    key = info.st_mtime_ns, info.st_size, info.st_ino
    held = _parsed.get(path)
    if held is None or held[0] != key:
        held = _parsed[path] = key, _load(path)
    return held[1]


def _newest_first(folder: Path, now: float) -> list[tuple[str, Path, float]]:
    """(tool, path, age) of the readings, the latest written first. Removes
    what a status line that was stopped left half written."""
    out = []
    try:
        with os.scandir(folder) as entries:
            names = [e.name for e in entries]
    except OSError:
        return []
    for name in names:
        path = folder / name
        try:
            info = path.lstat()
            if name.startswith(".tmp-limits-"):
                if now - info.st_mtime > 3600:
                    path.unlink()
                continue
        except OSError:
            continue
        match = _NAME.fullmatch(name)
        if match is not None and stat.S_ISREG(info.st_mode):
            out.append((match[1], path, now - info.st_mtime))
    return sorted(out, key=lambda f: (f[2], f[1].name))


def read_folder(home: Path, now: float) -> list[dict]:
    """The ``limits`` field from all readings. Removes what is old, only names of our own pattern."""
    found: dict[tuple[str, str], list[dict]] = {}
    counted = 0
    folder = state_folder(home)
    files = _newest_first(folder, now)
    for path in set(_parsed) - {f[1] for f in files}:
        if path.parent == folder:
            del _parsed[path]
    for tool, path, age in files:
        windows = _cached(path)
        if age > _KEPT_S or (windows and all(w[3] <= now for w in windows)):
            try:
                path.unlink()
            except OSError:
                pass
            continue
        if counted >= _MOST_FILES:
            continue  # still looked at, so that old ones are tidied
        counted += 1
        by_bucket: dict[str, dict] = {}
        for bucket, kind, used, reset in windows or []:
            if reset <= now + _MOST_AHEAD_S:  # only this window is left out
                by_bucket.setdefault(bucket, {})[kind] = (used, reset)
        for bucket, one in by_bucket.items():
            found.setdefault((tool, bucket), []).append(one)
    return _entries(found, now)


class Limits:
    """What the collector remembers of the controller's answers about limits."""

    def __init__(self, home: str | Path):
        self.home = Path(home)
        self.taken = False  # the last accepted answer named it
        self._sent: list | None = None
        self._refused = False  # a message with them was not taken: do not hurry

    def put(self, body: dict) -> None:
        """Into a message about to be sent: with a full list, and on change."""
        if not self.taken:
            return
        try:
            found = read_folder(self.home, time.time())
        except Exception as exc:
            logger.warning("the AI limits could not be read (%s)", type(exc).__name__)
            return
        if found and (body["full"] or found != self._sent):
            body["limits"] = found

    def accepted(self, body: dict, names: object) -> bool:
        """After a 200. *names* is its ``takes``, None when it could not be
        read: then nothing on disk changes. True: there is something new to say."""
        was = self._note(body, names)
        if was is None:
            return False
        self._apply("limits" in names)
        return self.taken and not was and not self._refused

    async def answered(self, body: dict, names: object) -> bool:
        """``accepted`` for the event loop: what is remembered changes on it,
        only the writing of files is done beside it."""
        was = self._note(body, names)
        if was is None:
            return False
        await asyncio.to_thread(self._apply, "limits" in names)
        return self.taken and not was and not self._refused

    def _note(self, body: dict, names: object) -> bool | None:
        """Whether limits were taken before this answer; None: it says nothing."""
        if "limits" in body:
            self._sent, self._refused = body["limits"], False
        if not isinstance(names, (list, tuple)):
            self.taken = False
            return None
        was, self.taken = self.taken, "limits" in names
        if not (was and self.taken):  # switched off or newly on: say them all
            self._sent = None
        return was

    def _apply(self, on: bool) -> None:
        try:
            (set_up if on else take_away)(self.home)
        except Exception as exc:
            logger.warning("the AI limits status line could not be set (%s)", type(exc).__name__)

    def forget(self) -> None:
        """No answer, a refusal or another controller: send no limits until
        an answer asks again. What is on disk stays."""
        self.taken = False
        self._sent = None

    def refused(self) -> None:
        """A message with limits was refused. The next one that asks for them
        gets them at the usual pace, not at once: no hammering."""
        self.forget()
        self._refused = True
