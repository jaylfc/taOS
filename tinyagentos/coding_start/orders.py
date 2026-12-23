"""What a place accepts: signed orders of a few fixed kinds, each once.

An order holds ids and choices, never a command, an argument or a first prompt.
Unknown fields and kinds are refused also with a good signature: a controller
that was taken over gets nothing here that is not on this page.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tinyagentos.coding_start.catalogue import mode_of

PREFIX = b"taos-session-order-v1\n"
PURPOSE = "session-start"
MAX_AGE_S = 60
MAX_ORDER = 64 * 1024
MAX_FILE = 1024 * 1024
_HOUR = 3600
LOCK_WAIT_S = 5.0

_ID = re.compile(r"[0-9a-f]{32}")
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_REF = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}")  # as token_urlsafe() makes them, also with - first


class NotAccepted(Exception):
    """The order is not carried out; the text says why."""


def _text(limit: int) -> Callable[[object], bool]:
    return lambda v: isinstance(v, str) and len(v) <= limit and (not v or v.isprintable())


def _like(pattern: re.Pattern, limit: int = 128) -> Callable[[object], bool]:
    return lambda v: isinstance(v, str) and len(v) <= limit and pattern.fullmatch(v) is not None


def _is_bool(v: object) -> bool:
    return isinstance(v, bool)


_ALL = {
    "purpose": lambda v: v == PURPOSE,
    "kind": lambda v: isinstance(v, str),
    "id": _like(_ID),
    "place": _like(_REF),
    "owner": _like(_REF),
    "device": _like(_REF),
    "device_name": _text(64),
    "issued": lambda v: isinstance(v, int) and not isinstance(v, bool),
}
_FOLDER = {"root": _like(_REF), "path": _text(4096)}
_KINDS = {
    "folders": _FOLDER,
    "make-folder": {**_FOLDER, "name": _text(255)},
    "tools": {},
    # ``trusts``: the folder the yes was given for, as it was shown. Empty without a yes.
    "start": {**_FOLDER, "tool": _like(_WORD, 40), "mode": _like(_WORD, 40), "trust": _is_bool, "trusts": _text(4096)},
    "end": {"run": _like(_ID)},
    "end-all": {},
}


def read_private(path: str | os.PathLike) -> dict:
    """A small file of our own. A session runs as the same user and may have put
    anything in its place: OSError or ValueError then, never a hang."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a file")
        raw = f.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError("too long")
    try:
        data = json.loads(raw)
    except RecursionError as exc:
        raise ValueError("too deep") from exc
    if not isinstance(data, dict):
        raise ValueError("looks different")
    return data


def _once(pairs: list[tuple[str, object]]) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a field twice")
    return out


def _no_constants(name: str):
    raise ValueError(name)


def check_choices(kind: str, choices: dict) -> None:
    """The part of an order that a person chooses: exactly these fields. Used by
    the side that makes orders too, so that both mean the same."""
    fields = _KINDS.get(kind)
    if fields is None:
        raise NotAccepted("an unknown kind of order")
    if choices.keys() != fields.keys():
        raise NotAccepted("fields are missing or unknown")
    for name, good_value in fields.items():
        if not good_value(choices[name]):
            raise NotAccepted(f"{name} is not right")
    if kind == "start" and choices["trust"] != bool(choices["trusts"]):
        raise NotAccepted("a yes without its folder, or the reverse")


def read_order(body: str, signature: str, *, verify: Callable[[bytes, str], bool], place: str, owner: str,
               now: float) -> dict:
    """The checked order, or NotAccepted. ``verify`` holds the hub's key."""
    try:
        raw = body.encode()
        good = len(raw) <= MAX_ORDER and verify(PREFIX + raw, signature) is True
    except Exception as exc:  # noqa: BLE001 - whatever goes wrong here, it is not proven
        raise NotAccepted("the signature cannot be checked") from exc
    if not good:
        raise NotAccepted("the signature is not right")
    try:
        order = json.loads(body, object_pairs_hook=_once, parse_constant=_no_constants)
    except (ValueError, RecursionError) as exc:
        raise NotAccepted("not an order") from exc
    if not isinstance(order, dict) or not isinstance(order.get("kind"), str) or order["kind"] not in _KINDS:
        raise NotAccepted("an unknown kind of order")
    check_choices(order["kind"], {k: v for k, v in order.items() if k not in _ALL})
    for name, good_value in _ALL.items():
        if name not in order or not good_value(order[name]):
            raise NotAccepted(f"{name} is not right")
    if not place or order["place"] != place or not owner or order["owner"] != owner:
        raise NotAccepted("for another place or owner")
    if order["issued"] > now + MAX_AGE_S:
        raise NotAccepted("from the future, one of the clocks is wrong")
    if order["issued"] < now - MAX_AGE_S:
        raise NotAccepted("too old")
    return order


@dataclass(frozen=True)
class Limits:
    """Per hour. They come from a file only root can change, never from an order."""

    risky: int = 3
    trusts: int = 5


class Book:
    """The orders of the last hour. Written before anything is done."""

    def __init__(self, path: str | os.PathLike, limits: Limits):
        self._path = Path(path)
        self._limits = limits

    def claim(self, order: dict, now: float, *, wait_s: float | None = None) -> None:
        """Use the order up, or NotAccepted."""
        ending = order["kind"] in ("end", "end-all")
        trust = bool(order.get("trust"))
        mode = mode_of(order["tool"], order["mode"]) if order["kind"] == "start" else None
        if order["kind"] == "start" and mode is None:
            raise NotAccepted("this tool or mode is not offered")
        risky = mode is not None and mode.needs_pin
        try:
            lock = os.open(f"{self._path}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except OSError as exc:
            raise NotAccepted("the book of orders cannot be written") from exc
        try:
            until = time.monotonic() + (LOCK_WAIT_S if wait_s is None else wait_s)
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= until:
                        raise NotAccepted("the book of orders is held by something else") from None
                    time.sleep(0.02)
            newest, seen, ended = self._read()
            if order["kind"] == "start" and order["issued"] <= ended:
                raise NotAccepted("ordered before everything was ended")
            if order["kind"] == "end-all":
                ended = max(ended, order["issued"])
            if any(s[0] == order["id"] for s in seen):
                raise NotAccepted("the same order twice")
            if order["issued"] < newest - MAX_AGE_S:
                raise NotAccepted("too old, a newer one was here already. If a clock was wrong before, "
                                  f"stop the service and remove {self._path}")
            newest = max(newest, order["issued"])
            # By the newest time seen: a clock that is set back frees nothing.
            clock = max(now, newest)
            seen = [s for s in seen if s[1] > clock - _HOUR]
            full = not ending and ((risky and sum(s[2] for s in seen) >= self._limits.risky)
                                   or (trust and sum(s[3] for s in seen) >= self._limits.trusts))
            seen.append([order["id"], clock, int(risky and not full), int(trust and not full)])
            self._write(newest, seen, ended)
        finally:
            os.close(lock)
        if full:
            raise NotAccepted("the limit for this hour is reached")

    def _read(self) -> tuple[int, list[list], int]:
        try:
            data = read_private(self._path)
        except FileNotFoundError:
            return 0, [], 0
        except (OSError, ValueError) as exc:
            raise NotAccepted("the book of orders cannot be read") from exc
        try:
            newest, seen, ended = data["newest"], data["orders"], data["ended"]
            good = isinstance(newest, int) and isinstance(ended, int) and isinstance(seen, list) and all(
                len(s) == 4 and isinstance(s[0], str) and all(isinstance(v, (int, float)) for v in s[1:]) for s in seen)
        except (KeyError, TypeError):
            good = False
        if not good:
            raise NotAccepted("the book of orders looks different")
        return newest, seen, ended

    def _write(self, newest: int, seen: list[list], ended: int) -> None:
        name = f"{self._path}.{secrets.token_hex(6)}"
        try:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump({"newest": newest, "orders": seen, "ended": ended}, f)
                    f.flush()
                    os.fsync(f.fileno())
                os.rename(name, self._path)
            except BaseException:
                os.unlink(name)
                raise
        except OSError as exc:
            raise NotAccepted("the book of orders cannot be written") from exc
