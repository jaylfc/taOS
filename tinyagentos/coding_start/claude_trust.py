"""Claude Code's own setting that says a folder is trusted.

Measured with 2.1.356 and 2.1.357: the setting is ``projects[<folder>].hasTrustDialogAccepted``
in ``~/.claude.json``. The folder is the real path, and inside a git project the
top of that project. Its sessions take the folder ``.claude.json.lock`` as a
lock, write a new file and rename it. A lock that is older than about ten
seconds they clear, and after waiting some 1.6 s for a young one they write
without it. So the lock is held only shortly, and before the rename the file and
the lock must still be the ones we saw.

The same file holds the sign-in, so a lost change is worse than a question.
Whenever something is unclear nothing is written: the session starts anyway and
its question waits at the computer.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import json
import os
import secrets
import stat
import time

FILE = ".claude.json"
LOCK = FILE + ".lock"
LOCK_WAIT_S = 5.0
HOLD_S = 1.0
MAX_BYTES = 32 * 1024 * 1024
FLAG = "hasTrustDialogAccepted"


class NotWritten(Exception):
    """Nothing was changed; the text says why."""


def _no_constants(name: str):
    raise ValueError(name)


def _checked(home: str, folder: str) -> tuple[str, str]:
    home = os.path.realpath(home)
    if not folder.startswith("/") or os.path.realpath(folder) != folder:
        raise NotWritten("not a real path")
    if not folder.startswith(home + "/"):
        raise NotWritten("not below home")
    if not os.path.isdir(folder):
        raise NotWritten("not a folder")
    return home, folder


def trust_name(home: str | os.PathLike, folder: str) -> str:
    """The folder the tool looks under, which is the one to show and to ask for."""
    home, folder = _checked(os.fspath(home), folder)
    at = folder
    while True:
        try:
            mode = os.lstat(os.path.join(at, ".git")).st_mode
        except FileNotFoundError:
            mode = 0
        if mode:
            # A .git that is no folder belongs to a linked worktree or submodule: not measured.
            if not stat.S_ISDIR(mode) or not at.startswith(home + "/"):
                raise NotWritten("the git project is somewhere else")
            return at
        if at == "/":
            return folder
        at = os.path.dirname(at)


def _read(dir_fd: int) -> tuple[dict, os.stat_result]:
    try:
        fd = os.open(FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=dir_fd)
    except OSError as exc:
        raise NotWritten("no settings file, or a link") from exc
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1:
            raise NotWritten("the settings file is not only ours")
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise NotWritten("the settings file is too big")
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=_no_constants)
    except (ValueError, RecursionError) as exc:
        raise NotWritten("the settings file is not readable") from exc
    if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict):
        raise NotWritten("the settings file looks different")
    return data, info


def _write_new(dir_fd: int, data: dict, mode: int) -> str:
    try:
        text = json.dumps(data, indent=2, allow_nan=False).encode()
    except (ValueError, RecursionError) as exc:  # 1e400 is read as infinity, which is not JSON
        raise NotWritten("the settings file holds a number that would change") from exc
    name = f"{FILE}.tmp.{os.getpid()}.{secrets.token_hex(6)}"
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=dir_fd)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), mode)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        os.unlink(name, dir_fd=dir_fd)
        raise
    return name


def _same(a: os.stat_result, b: os.stat_result) -> bool:
    return (a.st_dev, a.st_ino, a.st_size, a.st_mtime_ns) == (b.st_dev, b.st_ino, b.st_size, b.st_mtime_ns)


class _Lock:
    """The tool's own lock folder. Another session can clear it when we are slow."""

    def __init__(self, dir_fd: int):
        self._dir_fd = dir_fd

    def __enter__(self) -> _Lock:
        until = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                os.mkdir(LOCK, 0o700, dir_fd=self._dir_fd)
                break
            except FileExistsError:
                if time.monotonic() >= until:
                    raise NotWritten("another session holds the settings file") from None
                time.sleep(0.02)
        self._since = time.monotonic()
        self._mine = self._seen()
        return self

    def _seen(self) -> tuple[int, int] | None:
        """The number alone does not do: it can be given again."""
        try:
            info = os.stat(LOCK, dir_fd=self._dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        return info.st_ino, info.st_mtime_ns

    def _ours(self) -> bool:
        return self._mine is not None and self._seen() == self._mine

    def check(self) -> None:
        if not self._ours():
            raise NotWritten("another session took the lock")
        if time.monotonic() - self._since > HOLD_S:
            raise NotWritten("it took too long")

    def __exit__(self, *_) -> None:
        if self._ours():
            os.rmdir(LOCK, dir_fd=self._dir_fd)


def _change(dir_fd: int, folder: str, lock: _Lock) -> None:
    data, before = _read(dir_fd)
    project = data.setdefault("projects", {}).setdefault(folder, {})
    if not isinstance(project, dict):
        raise NotWritten("the settings file looks different")
    if project.get(FLAG) is True:
        return
    project[FLAG] = True
    name = _write_new(dir_fd, data, stat.S_IMODE(before.st_mode))
    try:
        if not _same(before, os.stat(FILE, dir_fd=dir_fd, follow_symlinks=False)):
            raise NotWritten("somebody else changed the settings file")
        lock.check()
        os.rename(name, FILE, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        os.unlink(name, dir_fd=dir_fd)
        raise


def known(home: str | os.PathLike) -> dict[str, bool]:
    """The folders the tool knows, and whether each is trusted."""
    dir_fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        data, _ = _read(dir_fd)
    finally:
        os.close(dir_fd)
    return {name: isinstance(p, dict) and p.get(FLAG) is True for name, p in data.get("projects", {}).items()}


def trust(home: str | os.PathLike, folder: str) -> None:
    """Store the person's yes to exactly this folder, or raise NotWritten."""
    home, folder = _checked(os.fspath(home), folder)
    if trust_name(home, folder) != folder:
        raise NotWritten("the tool asks for the whole git project")
    try:
        dir_fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as exc:
        raise NotWritten("no home") from exc
    try:
        with _Lock(dir_fd) as lock:
            _change(dir_fd, folder, lock)
            data, _ = _read(dir_fd)
            if (data.get("projects", {}).get(folder) or {}).get(FLAG) is not True:
                raise NotWritten("the change did not stay")
    except OSError as exc:
        raise NotWritten("the settings file cannot be written") from exc
    finally:
        os.close(dir_fd)
