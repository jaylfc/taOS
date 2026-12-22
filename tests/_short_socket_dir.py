"""A short private folder for tests that open a unix socket."""

import os
import tempfile
from pathlib import Path

# Linux's sockaddr_un.sun_path holds 108 bytes including the terminating NUL.
_SUN_PATH_MAX = 107
# Room left inside the folder for "/" and the socket's file name.
_NAME_ROOM = 40


def short_socket_dir(prefix: str) -> Path:
    """Return a new 0700 folder that unix sockets can be bound in.

    It is made in the normal temp folder when the path leaves room for a
    socket name, and under /tmp when TMPDIR is too long for that. The caller
    removes it.
    """
    path = tempfile.mkdtemp(prefix=prefix)
    if len(os.fsencode(path)) + _NAME_ROOM > _SUN_PATH_MAX:
        os.rmdir(path)
        path = tempfile.mkdtemp(prefix=prefix, dir="/tmp")
    return Path(path)
