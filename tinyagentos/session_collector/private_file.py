"""Reading a small file that decides where the credential goes, or is it."""
from __future__ import annotations

import os
import stat
from pathlib import Path

_LIMIT = 4096


def read_private(path: Path, *, forbidden: int) -> str:
    """The text of a regular file of this user with none of the ``forbidden``
    mode bits, not reached through a symbolic link. Raises ``SystemExit`` with
    one plain line otherwise."""
    try:
        # NONBLOCK: a pipe in its place must not hang the collector.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise SystemExit("is not a regular file")
            if info.st_uid != os.geteuid():
                raise SystemExit("belongs to another user")
            if stat.S_IMODE(info.st_mode) & forbidden:
                raise SystemExit("has too wide a mode; chmod 600 it")
            data = os.read(fd, _LIMIT + 1)
        finally:
            os.close(fd)
        if len(data) > _LIMIT:
            raise SystemExit("is too large")
        return data.decode().strip()
    except OSError as exc:
        raise SystemExit(f"cannot be read ({exc.strerror})") from None
    except UnicodeDecodeError:
        raise SystemExit("is not text") from None
