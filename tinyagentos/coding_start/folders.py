"""The folders of a machine a device may choose from, and which may be trusted.

A path from outside is only ever a list of names below a root the owner chose.
Every part is opened from the one before, never through a link, and what was
checked is the opened folder, not its name. Hidden parts are refused.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import os
import stat
import unicodedata
from collections.abc import Iterable

MAX_SHOWN = 200
MAX_LOOKED = 2000  # entries, when looking for other projects further down
MAX_DEPTH = 32
LOOK_LEVELS = 3
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_SETTINGS = (".claude", ".mcp.json")
_LOADED = (".git", ".mcp.json", "CLAUDE.md")
_SYSTEM = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/proc", "/root", "/run", "/sbin", "/sys", "/usr", "/var")


class Refused(Exception):
    """The folder is not one a device may use; the text says why."""


def _good_name(name: str) -> bool:
    try:
        size = len(name.encode())
    except UnicodeEncodeError:
        return False
    return (0 < size <= 255 and "/" not in name and not name.startswith((".", "-")) and name == name.strip()
            and not any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in name))


def _shown(name: str) -> bool:
    """A name that exists already may look odd, but a device must be able to send it back."""
    try:
        size = len(name.encode())
    except UnicodeEncodeError:
        return False
    return (0 < size <= 255 and not name.startswith(".")
            and not any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in name))


def _kind(name: str, dir_fd: int) -> int:
    """The file type of an entry, 0 if there is none."""
    try:
        return stat.S_IFMT(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        return 0


class Folder:
    """One opened folder. ``path`` is for showing and for the tool's settings."""

    def __init__(self, root: Root, parts: list[str], fds: list[int]):
        self._root, self._parts, self._fds = root, parts, fds
        self.fd = fds[-1]
        self.path = os.path.join(root.path, *parts)

    def __enter__(self) -> Folder:
        return self

    def __exit__(self, *_) -> None:
        for fd in self._fds:
            os.close(fd)

    def _id(self) -> tuple[int, int]:
        info = os.fstat(self.fd)
        return info.st_dev, info.st_ino

    def still_there(self) -> bool:
        """The name still leads to this very folder."""
        try:
            with self._root.open("/".join(self._parts)) as now:
                return now._id() == self._id()
        except Refused:
            return False

    def may_trust(self, projects: Iterable[str] = ()) -> str:
        """Why the yes to this folder has to be given at the computer, or ''.

        ``projects``: the folders the tool knows. Trust reaches everything
        below, so a folder with other projects in it is never trusted.
        """
        if not self._parts:
            return "root"
        try:
            own = _kind(".git", self.fd) == stat.S_IFDIR
            found = self._look(self.fd, LOOK_LEVELS, own, os.fstat(self.fd).st_dev, [MAX_LOOKED])
            if found:
                return found
            for project in projects:
                if project.startswith(self.path + "/") and self._is_project(project[len(self.path) + 1:].split("/")):
                    return "projects below"
        except OSError:
            return "cannot look inside"
        return ""

    def _look(self, fd: int, levels: int, own: bool, device: int, left: list[int]) -> str:
        below = []
        with os.scandir(fd) as entries:
            for entry in entries:
                left[0] -= 1
                if left[0] < 0:
                    return "too much to look through"
                if entry.is_dir(follow_symlinks=False) and entry.name != ".git":
                    below.append(entry.name)
        for name in below:
            child = os.open(name, _DIR, dir_fd=fd)
            try:
                if os.fstat(child).st_dev != device:
                    continue
                if _kind(".git", child) == stat.S_IFDIR:
                    return "projects below"
                if not own and any(_kind(mark, child) for mark in _SETTINGS):
                    return "settings below"
                if levels > 1 and (found := self._look(child, levels - 1, own, device, left)):
                    return found
            finally:
                os.close(child)
        return ""

    def _is_project(self, parts: list[str]) -> bool:
        fd = os.dup(self.fd)
        try:
            for part in parts:
                if part in ("", ".", ".."):
                    raise OSError("no real path")
                try:
                    child = os.open(part, _DIR, dir_fd=fd)
                except (FileNotFoundError, NotADirectoryError):
                    return False
                os.close(fd)
                fd = child
            return _kind(".git", fd) == stat.S_IFDIR
        finally:
            os.close(fd)

    def is_new(self, made: tuple[int, int] | None, home: str) -> bool:
        """The empty folder we made ourselves, and no project around it whose
        settings the tool could load, also not between home and the root."""
        if made is None or self._id() != tuple(made) or not self._parts:
            return False
        try:
            if os.listdir(self.fd):
                return False
            for fd in self._fds[:-1]:
                if any(_kind(mark, fd) for mark in _LOADED):
                    return False
            around = self._root.path
            while around != home:
                if not around.startswith(home + "/"):
                    return False
                if any(os.path.lexists(os.path.join(around, mark)) for mark in (*_LOADED, ".claude")):
                    return False
                around = os.path.dirname(around)
            if any(os.path.lexists(os.path.join(home, mark)) for mark in _LOADED):
                return False
            # .claude counts everywhere but in home, where it is the person's own.
            if any(_kind(".claude", fd) for fd in self._fds[1:-1]):
                return False
        except OSError:
            return False
        return True


class Root:
    """A folder the owner allows: home, or one they added in taOS."""

    def __init__(self, path: str | os.PathLike):
        self.path = os.path.realpath(path)
        if self.path == "/" or any(self.path == s or self.path.startswith(s + "/") for s in _SYSTEM):
            raise Refused("a system folder")
        try:
            self._fd = os.open(self.path, _DIR)
        except OSError as exc:
            raise Refused("cannot be opened") from exc
        if os.fstat(self._fd).st_uid != os.geteuid():
            os.close(self._fd)
            raise Refused("belongs to somebody else")

    def __enter__(self) -> Root:
        return self

    def __exit__(self, *_) -> None:
        os.close(self._fd)

    def open(self, path: str) -> Folder:
        parts = path.split("/") if path else []
        if len(parts) > MAX_DEPTH or not all(_shown(p) for p in parts):
            raise Refused("not a folder a device can choose")
        fds = [os.dup(self._fd)]
        try:
            for part in parts:
                fds.append(os.open(part, _DIR, dir_fd=fds[-1]))
        except OSError as exc:
            for fd in fds:
                os.close(fd)
            raise Refused("no such folder") from exc
        return Folder(self, parts, fds)

    def list(self, path: str) -> tuple[list[str], bool]:
        """The folders inside, and whether there are more than fit."""
        with self.open(path) as folder:
            try:
                with os.scandir(folder.fd) as entries:
                    names = [e.name for e in entries if _shown(e.name) and e.is_dir(follow_symlinks=False)]
            except OSError as exc:
                raise Refused("cannot be read") from exc
        names.sort(key=lambda n: (n.casefold(), n))
        return names[:MAX_SHOWN], len(names) > MAX_SHOWN

    def make(self, path: str, name: str) -> tuple[int, int]:
        """Make one folder. Returns device and inode, to know it again."""
        if not _good_name(name):
            raise Refused("not a good name")
        with self.open(path) as folder:
            try:
                os.mkdir(name, 0o755, dir_fd=folder.fd)
                info = os.stat(name, dir_fd=folder.fd, follow_symlinks=False)
            except FileExistsError as exc:
                raise Refused("exists already") from exc
            except OSError as exc:
                raise Refused("cannot be made") from exc
        return info.st_dev, info.st_ino
