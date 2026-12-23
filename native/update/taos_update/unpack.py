# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unpack a verified bundle beside the running version. Only plain files, folders and links that stay inside."""
import filecmp
import os
import posixpath
import subprocess
import tarfile
from pathlib import Path

from .config import VERSIONED, UpdateError
from .layout import shareable

OUTSIDE = ("usr/local/bin/", "usr/local/share/", "usr/share/taos/")   # installed file by file, from files/
TOPS = ("opt", "usr", "etc")


def _place(name: str) -> str | None:
    for top in VERSIONED:
        if name.startswith(f"opt/taos/{top}/"):
            return name.removeprefix("opt/taos/")
    return f"files/{name}" if name.startswith(OUTSIDE) else None   # kwin is the package's; etc is the person's


def _checked(member: tarfile.TarInfo) -> str:
    name = member.name.removeprefix("./").rstrip("/")
    bad = (name.startswith("/") or ".." in name.split("/") or name.split("/")[0] not in TOPS
           or not (member.isfile() or member.isdir() or member.issym()) or member.mode & 0o6000)
    if member.issym():
        target = posixpath.normpath(posixpath.join(posixpath.dirname(name), member.linkname))
        rel = _place(name)
        bad = bad or member.linkname.startswith("/") or (rel is not None and (_place(target) is None
                     or _place(target).startswith("files/") != rel.startswith("files/")))
    if bad:
        raise UpdateError(f"The update archive is unsafe ({name[:80]}), so it was not used.")
    return name


def unpack(archive: Path, dest: Path, previous: Path | None, pace, owner: int = 0) -> list:
    """Into `dest`; files equal to the ones in `previous` are linked, not written, when only `owner` can write them.
    Returns the versioned paths."""
    shipped = []
    proc = subprocess.Popen(["zstd", "-q", "-dc", str(archive)], stdout=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            for member in tar:
                rel = _place(_checked(member))
                if rel is None or member.isdir():
                    continue
                out = dest / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                if not out.parent.resolve().is_relative_to(dest.resolve()):
                    raise UpdateError("The update archive is unsafe (a path leaves it), so it was not used.")
                if member.issym():
                    os.symlink(member.linkname, out)
                else:
                    _write(out, tar.extractfile(member).read(), member.mode & 0o755 | 0o400,
                           previous / rel if previous else None, pace, owner)
                if not rel.startswith("files/"):
                    shipped.append(rel)
    except tarfile.TarError as exc:
        raise UpdateError("The update archive is damaged.") from exc
    finally:
        proc.stdout.close()
        proc.wait()
    if proc.returncode:
        raise UpdateError("The update archive is damaged.")
    return shipped


def _write(out: Path, data: bytes, mode: int, old: Path | None, pace, owner: int) -> None:
    if old and old.is_file() and not old.is_symlink() and shareable(old.lstat(), owner) \
            and old.stat().st_size == len(data) \
            and old.stat().st_mode & 0o777 == mode and old.read_bytes() == data:
        os.link(old, out, follow_symlinks=False)
        # checked again on the linked file itself: `old` may have been swapped or opened up in between
        if not out.is_symlink() and shareable(out.lstat(), owner) and out.lstat().st_mode & 0o777 == mode \
                and out.read_bytes() == data:
            return
        out.unlink()
    pace(len(data))
    with open(out, "xb") as fh:
        fh.write(data)
        os.fchmod(fh.fileno(), mode)
