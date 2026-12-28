"""Paths, durable file writes and host commands, shared by the taos-network modules.

Every change on disk goes through ``atomic_write`` or ``remove``: a power cut between any two of them
leaves each file either as it was or as it should be.
"""

import os
import subprocess
from pathlib import Path


def root() -> Path:
    return Path(os.environ.get("TAOS_ROOT") or "/")


def path(rel: str) -> Path:
    return root() / rel.lstrip("/")


def read(rel: str):
    """The file's bytes, or None when there is no such file."""
    try:
        return path(rel).read_bytes()
    except FileNotFoundError:
        return None


def text(rel: str) -> str:
    return (read(rel) or b"").decode("utf-8", "replace")


def sysfs(rel: str):
    """A kernel attribute, or None when it cannot be known: reading ``carrier`` of a port that is down
    fails (EINVAL), which is not the same as a port with nothing on it."""
    try:
        return path(rel).read_text().strip()
    except (OSError, UnicodeDecodeError):
        return None


def _sync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def make_dir(rel: str, mode: int = 0o755) -> None:
    directory = path(rel)
    if not directory.is_dir():
        directory.mkdir(parents=True, mode=mode)
        _sync_dir(directory.parent)
    if mode == 0o700:
        directory.chmod(mode)


def atomic_write(rel: str, data: bytes, mode: int = 0o644) -> None:
    """Write beside, sync, rename, sync the folder. An existing file keeps its mode and owner."""
    target = path(rel)
    make_dir(str(Path(rel).parent))
    try:
        old = target.stat()
        mode, owner = old.st_mode & 0o7777, (old.st_uid, old.st_gid)
    except FileNotFoundError:
        owner = None
    # a leading dot and the suffix: neither ifupdown's source globs nor NetworkManager read it
    temp = target.parent / f".{target.name}.taos-tmp"
    temp.unlink(missing_ok=True)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(data)
        os.fchmod(out.fileno(), mode)
        if owner and os.geteuid() == 0:
            os.fchown(out.fileno(), *owner)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, target)
    _sync_dir(target.parent)


def remove(rel: str) -> None:
    target = path(rel)
    if target.exists() or target.is_symlink():
        target.unlink()
        _sync_dir(target.parent)


def run(*argv: str, timeout: float = 10):
    """(exit status, standard output). A command that hangs or is missing counts as failed."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return done.returncode, done.stdout


def log(message: str) -> None:
    """Into the journal (the units) and the system log. Callers never pass a password."""
    try:  # unbuffered: a caller that went away must not stop the work, now or at exit
        os.write(2, f"taos-network: {message}\n".encode("utf-8", "replace"))
    except OSError:
        pass
    run("logger", "-t", "taos-network", "--", message, timeout=3)
