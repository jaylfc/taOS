"""Who may read the data directory: the account taOS runs as, nobody else.

``close_data_dir`` runs at every start, before the first file is read and after
all stores are open, so an install that was copied, restored or set up by hand
with wider rights is corrected without anybody typing a command. ``keep_closed``
repeats it while taOS runs, for entries that are first made later.

What it does, and only ever by taking rights away:

* files directly in the data directory (config, databases with their ``-wal``
  and ``-shm`` files, tokens, logs) lose the rights of group and others;
* folders directly in it become 0700, which closes everything below them. The
  files inside are left alone: some belong to app containers that run as other
  users and reach them through a mount, not through this path;
* the data directory itself becomes 0700.

Other services that read a part of it keep that part:

* model folders (``models``, ``llama-cpp``) stay as they are, because a model
  server may run as the person who installed it;
* a folder with the setgid bit, or a file given to another group, was shared
  with that group on purpose (memory indexes for qmd, the console secret) and
  keeps the group's rights; so does ``collections``, whose folders are shared
  one by one;
* what belongs to another account is left alone.

When one of these is in use the data directory stays passable (search
permission only, never listing), and every other entry is closed by itself.
"""
from __future__ import annotations

import asyncio
import logging
import os
import stat
from pathlib import Path

logger = logging.getLogger(__name__)

__all__ = ["close_data_dir", "create_private", "keep_closed"]

MODEL_DIRS = frozenset({"models", "llama-cpp"})
KEEP_CLOSED_INTERVAL_S = 300.0
# Written by the qmd maintenance step when qmd runs as another user and joins
# the service account's group.
QMD_DROPIN = Path("/etc/systemd/system/qmd.service.d/50-taos-data.conf")


def create_private(path: Path | str) -> None:
    """Create *path* empty and 0600 when it does not exist yet.

    For files another library opens by name: SQLite would create a database with
    the process umask, and gives ``-wal`` and ``-shm`` the database's mode.
    """
    if str(path).startswith((":memory:", "file:")):
        return
    try:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        pass


def _narrow(path: Path, st: os.stat_result, allowed: int) -> bool:
    """Take away the rights of *path* that *allowed* does not have."""
    mode = stat.S_IMODE(st.st_mode)
    wanted = mode & allowed
    if wanted == mode:
        return False
    os.chmod(path, wanted)
    return True


def close_data_dir(data_dir: Path, *, qmd_dropin: Path | None = None,
                   level: int = logging.WARNING) -> list[str]:
    """Close *data_dir* to other accounts; return the names that were changed.

    Never raises: a filesystem without modes must not stop the controller.
    """
    data_dir = Path(data_dir)
    if os.name != "posix":
        return []
    me = os.geteuid()
    changed: list[str] = []
    failed: list[str] = []
    others_pass = group_pass = False
    try:
        top = data_dir.stat()
        entries = sorted(data_dir.iterdir())
    except OSError as exc:
        if data_dir.exists():
            logger.warning("data directory rights not checked: %s", exc)
        return []

    for entry in entries:
        try:
            st = entry.lstat()
            is_dir = stat.S_ISDIR(st.st_mode)
            if not is_dir and not stat.S_ISREG(st.st_mode):
                continue  # a link's target or a socket is not ours to judge
            if st.st_uid != me:
                others_pass = others_pass or st.st_uid != 0
                continue
            if is_dir and entry.name in MODEL_DIRS:
                others_pass = others_pass or any(entry.iterdir())
                continue
            allowed = 0o700
            if is_dir and entry.name == "collections":
                allowed = 0o2750
                group_pass = group_pass or any(entry.iterdir())
            elif is_dir and st.st_mode & stat.S_ISGID:
                allowed = 0o2770
            elif not is_dir and st.st_gid not in (top.st_gid, os.getegid()) and st.st_mode & 0o040:
                allowed = 0o740
                others_pass = True
            if _narrow(entry, st, allowed):
                changed.append(entry.name)
        except FileNotFoundError:
            continue  # a -wal file goes away when its database is closed
        except OSError:
            failed.append(entry.name)

    allowed = 0o700
    if others_pass:
        allowed |= 0o011
    # 0710 is the installer's own choice for the same qmd case.
    if group_pass or (qmd_dropin or QMD_DROPIN).exists() or stat.S_IMODE(top.st_mode) & 0o077 == 0o010:
        allowed |= 0o010
    try:
        if top.st_uid == me and _narrow(data_dir, top, allowed | 0o7000):
            changed.append(".")
    except OSError:
        failed.append(".")

    if changed:
        logger.log(
            level,
            "data directory: other accounts on this machine could read %d entries, "
            "now closed to them: %s%s",
            len(changed), ", ".join(changed[:12]), " ..." if len(changed) > 12 else "",
        )
    if failed:
        logger.warning("data directory: rights could not be changed for: %s", ", ".join(failed[:12]))
    return changed


async def keep_closed(data_dir: Path, *, interval: float = KEEP_CLOSED_INTERVAL_S) -> None:
    """Repeat :func:`close_data_dir` for files and folders made after the start."""
    while True:
        await asyncio.sleep(interval)
        await asyncio.to_thread(close_data_dir, data_dir, level=logging.INFO)
