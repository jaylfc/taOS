# SPDX-License-Identifier: AGPL-3.0-or-later
"""/opt/taos/versions/<id>/{shell,apps,qt}, /opt/taos/current -> one of them, /opt/taos/<name> -> current/<name>.
<id> is <commit>-<build> ("adopted" for what was there before); older installs have folders named by commit alone,
which work the same."""
import ctypes
import os
import re
import shutil
import stat
import time
from pathlib import Path

from . import files
from .config import VERSIONED, Config, UpdateError

ADOPTED = "adopted"
_JUNK = re.compile(r"\.(prev|bak|rolledback)|\.rb-|\.part$|\.taos-new$")


def version_dir(cfg: Config, vid: str) -> Path:
    return cfg.opt / "versions" / vid


def current_id(cfg: Config) -> str | None:
    link = cfg.opt / "current"
    return os.path.basename(os.readlink(link)) if link.is_symlink() else None


def free_id(cfg: Config, name: str, recorded: set = frozenset()) -> str:
    """`name`, or name-2, name-3, ...: the first whose folder can be (re)made. One that is current, recorded as
    current or previous, or has a program running from it is never removed or written again."""
    kept, candidate, number = {current_id(cfg), *recorded}, name, 1
    while candidate in kept or (version_dir(cfg, candidate).is_dir() and in_use(cfg, version_dir(cfg, candidate))):
        number += 1
        candidate = f"{name}-{number}"
    return candidate


def point_current(cfg: Config, vid: str) -> None:
    files.symlink_atomic(f"versions/{vid}", cfg.opt / "current")


def shareable(found: os.stat_result, owner: int) -> bool:
    """Only its owner, root, can write it. A link to anyone else's file would let them change a verified version."""
    return found.st_uid == owner and not found.st_mode & 0o022


def _place(cfg: Config, source: Path, dest: Path, pace) -> None:
    """`source` at `dest`: a hard link when it is shareable, else a copy of our own that nobody else can write."""
    if shareable(os.lstat(source), cfg.owner):
        os.link(source, dest, follow_symlinks=False)
        # the name may be in a user's folder: judge what was really linked, not what was there a moment ago
        linked = os.lstat(dest)
        if stat.S_ISREG(linked.st_mode) and shareable(linked, cfg.owner):
            return
        os.unlink(dest)
    # the folder may be somebody's: never follow a link swapped in meanwhile, never wait on a pipe
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as fh:
        found = os.fstat(fh.fileno())
        if not stat.S_ISREG(found.st_mode):
            raise UpdateError(f"{source.name} is not a normal file, so nothing was changed.")
        pace(found.st_size)
        data = fh.read()
    with open(dest, "xb") as out:
        out.write(data)
        os.fchmod(out.fileno(), found.st_mode & 0o755)


def _link_tree(cfg: Config, source: Path, dest: Path, pace, skip_junk: bool = True) -> None:
    """Folders, hard links and symlinks; file data is written only for what is not shareable."""
    dest.mkdir(parents=True, exist_ok=True)
    for entry in os.scandir(source):
        if skip_junk and _JUNK.search(entry.name):
            continue
        target = dest / entry.name
        if entry.is_symlink():
            os.symlink(os.readlink(entry.path), target)
        elif entry.is_dir():
            _link_tree(cfg, Path(entry.path), target, pace, skip_junk)
        else:
            _place(cfg, Path(entry.path), target, pace)


def _exchange(a: Path, b: Path) -> None:
    """Swap two names in one step (renameat2 RENAME_EXCHANGE): there is no moment without /opt/taos/<name>."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2) != 0:
        raise OSError(ctypes.get_errno(), "renameat2 failed", str(a))
    files.fsync_dir(a.parent)


def adopt(cfg: Config, at=lambda step: None, pace=lambda size: None) -> None:
    """Move a hand or package installed desktop into the layout. Safe to run again after any interruption."""
    real = [n for n in VERSIONED if (cfg.opt / n).is_dir() and not (cfg.opt / n).is_symlink()]
    (cfg.opt / "versions").mkdir(parents=True, exist_ok=True)
    if current_id(cfg) is None and real:
        part = version_dir(cfg, f"{ADOPTED}.part")
        shutil.rmtree(part, ignore_errors=True)
        for name in real:
            _link_tree(cfg, cfg.opt / name, part / name, pace)
        os.sync()
        vid = free_id(cfg, ADOPTED)
        shutil.rmtree(version_dir(cfg, vid), ignore_errors=True)        # from a run that stopped here
        os.replace(part, version_dir(cfg, vid))
        at("adopted-copy")
        point_current(cfg, vid)
        at("adopted-current")
    keep = cfg.opt / "pre-update"
    for name in VERSIONED:
        spare = cfg.opt / f".{name}.swap"
        if name in real:
            spare.unlink(missing_ok=True) if spare.is_symlink() else None
            os.symlink(f"current/{name}", spare)
            _exchange(spare, cfg.opt / name)
            at(f"adopted-{name}")
        if spare.is_dir() and not spare.is_symlink():   # the original folder, kept whole
            keep.mkdir(exist_ok=True)
            os.replace(spare, keep / f"{name}-{time.time_ns()}")


def unadopt(cfg: Config) -> None:
    """Put the hand or package installed folders back under their own names: a first install that did not go
    through leaves the desktop as it found it. Safe to run again after any interruption."""
    keep = cfg.opt / "pre-update"
    for name in VERSIONED:
        path, spare = cfg.opt / name, cfg.opt / f".{name}.swap"
        originals = [p for p in (spare, *sorted(keep.glob(f"{name}-*"), reverse=True))
                     if p.is_dir() and not p.is_symlink()]
        if path.is_symlink() and originals:
            _exchange(originals[0], path)
            originals[0].unlink()          # the symlink, now under the folder's old spare name
        elif spare.is_symlink():
            spare.unlink()
    for left in keep.glob("*"):
        if left.is_symlink():
            left.unlink()
    if keep.is_dir() and not any(keep.iterdir()):
        keep.rmdir()
    if not any((cfg.opt / name).is_symlink() for name in VERSIONED):
        (cfg.opt / "current").unlink(missing_ok=True)
        files.fsync_dir(cfg.opt)


def carry(cfg: Config, old: Path, new: Path, old_shipped: list | None, pace) -> list:
    """Put into `new` what the running version has that no release shipped: local pieces."""
    carried, known = [], set(old_shipped or ())
    for top in VERSIONED:
        for folder, dirs, names in os.walk(old / top):
            rel_folder = Path(folder).relative_to(old)
            links = [d for d in dirs if os.path.islink(os.path.join(folder, d))]
            dirs[:] = [d for d in dirs if d not in links and not _JUNK.search(d)]
            for name in names + links:
                rel = str(rel_folder / name)
                target = new / rel
                if rel in known or _JUNK.search(name) or os.path.lexists(target):
                    continue
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                except FileExistsError as exc:
                    raise UpdateError(f"A local file is in the way of the new version: {rel}") from exc
                source = Path(folder, name)
                if source.is_symlink():
                    os.symlink(os.readlink(source), target)
                else:
                    _place(cfg, source, target, pace)
                carried.append(rel)
    return carried


def in_use(cfg: Config, path: Path) -> bool:
    needle = str(path) + "/"
    for maps in cfg.proc_dir.glob("[0-9]*/maps"):
        try:
            if needle in maps.read_text(errors="replace"):
                return True
        except OSError:
            continue
    return False


def prune(cfg: Config, keep: set) -> None:
    """Old version folders nobody runs from. Only folders this updater made. The version folder the boot guard
    points `current` back at is kept: that is the FIRST txn in the guard, the only one boot_check restores (a
    later untried change has no current-from of its own to point at)."""
    wanted = set(keep)
    guard = files.read_json(cfg.state_dir / "unconfirmed.json") or {}
    first = guard.get("txn") or (guard.get("txns") or [None])[0]
    if first:
        recorded = files.read_json(cfg.state_dir / "undo" / first / "current-from") or {}
        if recorded.get("id"):
            wanted.add(recorded["id"])
    for entry in (cfg.opt / "versions").glob("*"):
        if entry.name not in wanted and entry.is_dir() and not in_use(cfg, entry):
            shutil.rmtree(entry)
