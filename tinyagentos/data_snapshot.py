"""Pre-switch backup of the data dir.

Copies data/ to data-backups/pre-switch-<ts>/ before a branch switch, so a
switch to an incompatible branch can be recovered. Excludes large/regenerable
trees (models, workspace) and never recurses into data-backups itself.
"""
from __future__ import annotations

import logging
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_EXCLUDE = {"models", "workspace", "data-backups"}


class SnapshotError(RuntimeError):
    """A backup could not be made: the data folder is missing, or a copy failed.

    Raised by snapshot_data_dir_strict so a routine reports "failed" with the
    plain reason instead of logging a failed copy and going on.
    """


def _harden_perms(root: Path) -> None:
    """Recursively restrict *root* to owner-only: dirs 0o700, files 0o600.

    ``copytree``/``copy2`` preserve the source modes, so without this a secret
    copied into the backup could remain group/world-readable even though the
    top-level backup dir is 0o700. Best-effort: per-entry failures are ignored
    (non-POSIX / no perms). Symlinks are skipped — chmod would alter the link
    target's permissions, not the link.
    """
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames:
            p = os.path.join(dirpath, name)
            if os.path.islink(p):
                continue
            try:
                os.chmod(p, 0o700)
            except OSError:
                pass
        for name in filenames:
            p = os.path.join(dirpath, name)
            if os.path.islink(p):
                continue
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass


def snapshot_data_dir(data_dir: Path, prefix: str = "pre-switch") -> Optional[Path]:
    """Copy data_dir into data-backups/{prefix}-<ts>/, skipping _EXCLUDE.

    Returns the backup path, or None if data_dir doesn't exist. Best-effort:
    per-entry copy failures are logged, not raised.

    Security: the backup holds sensitive state (auth tokens, keys, secrets DB),
    so it is created owner-only (0o700). Symlinks are preserved as links and
    never dereferenced, so a symlink under data/ cannot pull arbitrary files
    outside data/ into the backup.
    """
    if not data_dir.exists():
        return None
    ts = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    backups_root = data_dir / "data-backups"
    backups_root.mkdir(parents=True, exist_ok=True)
    dest = backups_root / f"{prefix}-{ts}"
    dest.mkdir(parents=True, exist_ok=True)
    for d in (backups_root, dest):
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass  # non-POSIX / no perms — best effort
    for entry in data_dir.iterdir():
        if entry.name in _EXCLUDE:
            continue
        try:
            if entry.is_symlink():
                # Preserve as a link; never follow it (no arbitrary-file read).
                os.symlink(os.readlink(entry), dest / entry.name)
            elif entry.is_dir():
                shutil.copytree(entry, dest / entry.name, dirs_exist_ok=True, symlinks=True)
            else:
                shutil.copy2(entry, dest / entry.name, follow_symlinks=False)
        except OSError as exc:
            logger.warning("snapshot_data_dir: failed to copy %s: %s", entry.name, exc)
    # Tighten copied contents — copytree/copy2 preserved their source modes.
    _harden_perms(dest)
    logger.info("snapshot_data_dir: backed up data/ to %s", dest)
    return dest


def _copy_entry_strict(src, dst) -> None:
    """Copy one entry (a pathlib.Path) into *dst*. Raises SnapshotError on a real
    failure (tsk-phzxwl round 3, point 4).

    - symlinks are preserved as links and never dereferenced (security)
    - directories are copied recursively
    - regular files are copied with their metadata
    - sockets, fifos and devices are SKIPPED: they cannot be meaningfully
      copied, and one in a normal data folder must not sink the whole backup
    - a file that vanishes between listing and copying (a SQLite -wal, -shm or
      a temporary file) is NOT an error: it is simply gone
    - everything else (no permission, disk full, read error) is a failure
    """
    try:
        if src.is_symlink():
            if dst.is_symlink() or dst.exists():
                dst.unlink()
            os.symlink(os.readlink(src), dst)
        elif src.is_dir():
            dst.mkdir(exist_ok=True)  # no parents: a backup folder that is gone must not come back empty
            for child in os.scandir(src):
                _copy_entry_strict(Path(child.path), dst / child.name)
        elif src.is_file():
            shutil.copy2(src, dst, follow_symlinks=False)
        # else: socket / fifo / device -> skip, never a failure
    except FileNotFoundError as exc:
        if not dst.parent.is_dir():
            # The backup folder itself is gone: what was copied is lost.
            raise SnapshotError(f"the backup folder {dst.parent} disappeared") from exc
        if os.path.lexists(src) and exc.filename != os.fspath(src):
            # The source is still there: it is the copy that is missing.
            raise SnapshotError(f"the copy {dst} disappeared") from exc
        # The source vanished between listing and copying: not an error.
        return
    except OSError as exc:
        raise SnapshotError(f"{src}: {exc}") from exc


def snapshot_data_dir_strict(data_dir: Path, prefix: str = "auto") -> Path:
    """Copy data_dir into data-backups/{prefix}-<ts>-<uniq>/, skipping _EXCLUDE.

    The honest counterpart of snapshot_data_dir for a scheduled routine: a
    missing data folder, or any copy failure, raises SnapshotError naming what
    is missing or failed, so the run is recorded "failed" instead of "ok".
    The destination name carries the microsecond (so names sort by creation)
    and a unique suffix, so two backups never write into one folder.

    Security is identical to snapshot_data_dir: owner-only (0o700), symlinks
    preserved as links and never dereferenced. A socket or a file that vanishes
    mid-copy does not sink the backup (round 3, point 4); a real error does.
    """
    if not data_dir.exists():
        raise SnapshotError(f"the data folder {data_dir} does not exist")
    now = datetime.now(timezone.utc)  # one instant for both parts of the name
    ts = now.strftime("%Y%m%dT%H%M%S")
    backups_root = data_dir / "data-backups"
    backups_root.mkdir(parents=True, exist_ok=True)
    dest = backups_root / f"{prefix}-{ts}-{now.microsecond:06d}-{uuid.uuid4().hex[:8]}"
    dest.mkdir(parents=True, exist_ok=False)
    for d in (backups_root, dest):
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass  # non-POSIX / no perms, best effort
    failed: list[str] = []
    for entry in data_dir.iterdir():
        if entry.name in _EXCLUDE:
            continue
        try:
            _copy_entry_strict(entry, dest / entry.name)
        except SnapshotError as exc:
            failed.append(str(exc))
    _harden_perms(dest)
    if not failed and not dest.is_dir():
        failed.append(f"the backup folder {dest} disappeared")
    if failed:
        shutil.rmtree(dest, ignore_errors=True)
        raise SnapshotError("the backup copy failed for: " + "; ".join(failed))
    logger.info("snapshot_data_dir_strict: backed up data/ to %s", dest)
    return dest
