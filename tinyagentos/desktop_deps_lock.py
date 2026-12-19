"""Shared lock for desktop dependency installs across the rebuild paths."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator
from pathlib import Path

logger = logging.getLogger(__name__)

LOCK_NAME = ".taos-deps-op.lock"


@contextlib.asynccontextmanager
async def deps_install_lock(project_root: Path) -> AsyncIterator[None]:
    """Serialise npm installs and shell/Python dependency marker writes.

    The shell rebuild scripts and installer take the same flock(1) lock.
    Acquisition is best-effort: a read-only or unusual filesystem must not
    fail a rebuild, so callers keep the previous unlocked behaviour.
    """
    try:
        import fcntl
    except ImportError:
        yield
        return
    fd = None
    try:
        lock_dir = project_root / "static"
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path = lock_dir / LOCK_NAME
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
        try:
            os.chmod(lock_path, 0o666)
        except OSError:
            pass
        await asyncio.to_thread(fcntl.flock, fd, fcntl.LOCK_EX)
    except OSError as exc:
        logger.warning("Could not take desktop dependency lock (%s); continuing unlocked.", exc)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        yield
        return
    try:
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass
