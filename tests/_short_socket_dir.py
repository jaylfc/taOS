"""A short private folder for tests that open a unix socket."""

import os
import tempfile
from pathlib import Path

# Linux's sockaddr_un.sun_path holds 108 bytes including the terminating NUL.
_SUN_PATH_MAX = 107
# Room left inside the folder for "/" and the socket's file name.
_NAME_ROOM = 40
# The random characters tempfile.mkdtemp puts after the prefix.
_RANDOM_TAIL = 8


def short_socket_dir(prefix: str) -> Path:
    """Return a new 0700 folder that unix sockets can be bound in.

    It is made in the normal temp folder when the path leaves room for a
    socket name, and under /tmp when TMPDIR is too long for that. The caller
    removes it. When even /tmp cannot hold the prefix plus a socket name, it
    raises instead of returning a folder that is too long again.
    """
    # Checked before any folder is made: a very long prefix would make mkdtemp
    # itself fail with an OSError that does not name the cause.
    shortest = len(os.fsencode(f"/tmp/{prefix}")) + _RANDOM_TAIL
    if shortest + _NAME_ROOM > _SUN_PATH_MAX:
        raise ValueError(
            f"prefix {prefix!r} is too long for a unix-socket folder even "
            f"under /tmp (path {shortest} bytes, a socket name "
            f"needs {_NAME_ROOM} more, limit {_SUN_PATH_MAX}); make the "
            f"prefix short enough"
        )
    path = tempfile.mkdtemp(prefix=prefix)
    if len(os.fsencode(path)) + _NAME_ROOM > _SUN_PATH_MAX:
        os.rmdir(path)
        path = tempfile.mkdtemp(prefix=prefix, dir="/tmp")
    return Path(path)
