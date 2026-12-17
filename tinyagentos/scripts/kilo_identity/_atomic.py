"""Durable atomic file write for the container-side identity modules.

This package is pushed into the agent container on its own, so it cannot import
tinyagentos.atomic_io; this is the same recipe (temp in the target directory,
fsync the file, rename, fsync the directory, remove the temp on any error).
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path


def atomic_write(path: Path, text: str, mode: int) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".kilo-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
            fh.flush()
            os.fchmod(fh.fileno(), mode)
            os.fsync(fh.fileno())
        os.replace(temp_name, path)  # atomic-io-exempt: standalone container module, fsynced and cleaned up here
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
