"""The collector's side of AI limits: the readings folder, the message field,
and setting up or taking away when the controller says so.

Nothing here raises into the sending of the session list."""
from __future__ import annotations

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


def _newer(new: tuple, old: tuple) -> bool:
    """(used, resets_at): the later reset wins, within the same one the higher use."""
    if abs(new[1] - old[1]) > _SAME_RESET_S:
        return new[1] > old[1]
    return new[0] > old[0]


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
    """The ``limits`` field from all readings, one entry for each tool and
    bucket. Removes what is old, only names of our own pattern."""
    found: dict[tuple[str, str], list[dict]] = {}
    counted = 0
    for tool, path, age in _newest_first(state_folder(home), now):
        windows = _load(path)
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
            by_bucket.setdefault(bucket, {})[kind] = (used, reset)
        for bucket, one in by_bucket.items():
            found.setdefault((tool, bucket), []).append(one)
    out = []
    for (tool, bucket), sessions in sorted(found.items()):
        week = max((s["week"][1] for s in sessions if "week" in s), default=None)
        merged: dict[str, tuple] = {}
        for session in sessions:
            if "week" in session and session["week"][1] < week - _SAME_RESET_S:
                continue  # from before the week rolled over: its 5h too
            for kind, value in session.items():
                if kind not in merged or _newer(value, merged[kind]):
                    merged[kind] = value
        out.append({"tool": tool, "bucket": bucket, "windows": [
            {"kind": k, "used": merged[k][0], "resets_at": merged[k][1]}
            for k in ("5h", "week") if k in merged]})
    return out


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
        if "limits" in body:
            self._sent, self._refused = body["limits"], False
        if not isinstance(names, (list, tuple)):
            self.taken = False
            return False
        was, self.taken = self.taken, "limits" in names
        try:
            (set_up if self.taken else take_away)(self.home)
        except Exception as exc:
            logger.warning("the AI limits status line could not be set (%s)", type(exc).__name__)
        return self.taken and not was and not self._refused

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
