"""One guarded entry point for every archive taOS extracts from an upload.

An uploaded ``.taosapp``, ``.taostheme`` or backup tarball is attacker
controlled: a 40 KB zip can declare gigabytes of uncompressed content, and
``zipfile.read()`` inflates that declared size straight into memory. The guards
below therefore run over the archive's own index -- ``infolist()`` /
``getmembers()`` -- BEFORE a single member is read, because once a member has
been read the memory is already gone.

Every extraction site routes through here (``userspace/package.py``,
``themes/package.py``, ``routes/settings.py::restore_backup``) so a new one
cannot ship without the limits. Callers translate :class:`ArchiveError` into
whatever their own surface raises or returns.
"""

from __future__ import annotations

import asyncio
import gzip
import logging
import os
import re
import shutil
import sys
import tarfile
import uuid
import zipfile
import zlib
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractContextManager, asynccontextmanager, contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

# Bomb defenses: cap the declared uncompressed total, the per-member size and
# the member count. Sized so a 4 GB Pi survives a hostile upload while the
# largest legitimate package (an app bundle) still installs.
MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 10_000

# tarfile.FilterError only exists on Pythons carrying PEP 706. An empty tuple in
# an `except` clause never matches, so the handler stays valid either way.
_FILTER_ERRORS: tuple[type[BaseException], ...] = (
    (tarfile.FilterError,) if hasattr(tarfile, "FilterError") else ()
)

# No legitimate tar read during header walking or extraction asks for more than
# this (extractall requests 16 KiB chunks; headers are 512 bytes).
MAX_HELPER_READ_BYTES = 1024 * 1024

_HELPER_TYPES = (
    tarfile.GNUTYPE_LONGNAME,
    tarfile.GNUTYPE_LONGLINK,
    tarfile.XHDTYPE,
    tarfile.XGLTYPE,
    tarfile.SOLARIS_XHDTYPE,
)


class _HelperSizeGuardTarInfo(tarfile.TarInfo):
    """Refuses a GNU/PAX helper record whose declared size exceeds the cap,
    before tarfile reads (and the gzip layer decompresses) its payload."""

    def _proc_member(self, tarfile_obj):
        if self.type in _HELPER_TYPES and self.size > MAX_HELPER_READ_BYTES:
            raise ArchiveError(
                f"tar helper record of {self.size} bytes exceeds {MAX_HELPER_READ_BYTES}"
            )
        return super()._proc_member(tarfile_obj)


class ArchiveError(Exception):
    """Raised when an archive is unsafe to extract (bomb limits, unsafe member)."""


class _ReadSizeGuard:
    """Wraps a file-like object and refuses reads larger than `cap`."""

    def __init__(self, wrapped, cap: int) -> None:
        self._wrapped = wrapped
        self._cap = cap

    def read(self, size=-1):
        if size is None or size < 0 or size > self._cap:
            raise ArchiveError(
                f"archive read of {size} bytes exceeds {self._cap} "
                f"(oversized tar header record)"
            )
        return self._wrapped.read(size)

    def __getattr__(self, name):
        return getattr(self._wrapped, name)


@contextmanager
def open_tar_gz(fileobj, *, kind="archive"):
    """Open a gzip-compressed tar with a read-size guard on the decompressor.

    The guard is installed before ``tarfile.open`` so that a PAX or GNU helper
    record that is consumed during opening (or during ``next()``) cannot force
    the whole helper payload through the decompressor before ``check_tar_limits``
    sees the offending header.
    """
    gz = gzip.GzipFile(fileobj=fileobj, mode="rb")
    guard = _ReadSizeGuard(gz, MAX_HELPER_READ_BYTES)
    tar = None
    try:
        tar = tarfile.open(fileobj=guard, mode="r:", tarinfo=_HelperSizeGuardTarInfo)
    except (tarfile.ReadError, gzip.BadGzipFile, EOFError, zlib.error) as exc:
        gz.close()
        raise ArchiveError(f"{kind} is not a valid gzip tarball") from exc
    except BaseException:
        gz.close()
        raise
    try:
        try:
            yield tar
        except (tarfile.ReadError, gzip.BadGzipFile, EOFError, zlib.error) as exc:
            raise ArchiveError(f"{kind} is not a valid gzip tarball") from exc
    finally:
        if tar is not None:
            tar.close()
        gz.close()


class _DeclaredSizeBudget:
    """The three caps, applied one member at a time.

    Feeding members one by one rather than judging a finished list is what lets
    a streaming caller stop at the first offending header instead of after the
    whole archive has been walked. Limits default to the module constants and
    are resolved here rather than in a signature so a test (or a caller wanting
    a tighter cap) can override them by patching the module attribute.
    """

    def __init__(
        self,
        *,
        kind: str,
        max_members: int | None,
        max_member_bytes: int | None,
        max_uncompressed_bytes: int | None,
    ) -> None:
        self.kind = kind
        self.max_members = MAX_MEMBERS if max_members is None else max_members
        self.max_member_bytes = (
            MAX_MEMBER_BYTES if max_member_bytes is None else max_member_bytes
        )
        self.max_uncompressed_bytes = (
            MAX_UNCOMPRESSED_BYTES
            if max_uncompressed_bytes is None
            else max_uncompressed_bytes
        )
        self.count = 0
        self.total_uncompressed = 0

    def add(self, name: str, size: int) -> None:
        """Account for one member; raise as soon as any cap is crossed."""
        self.count += 1
        if self.count > self.max_members:
            raise ArchiveError(
                f"{self.kind} has too many files ({self.count} > {self.max_members})"
            )
        # A negative size is never legitimate, and ``size > cap`` is False for
        # every negative value: unchecked, it would clear the per-member cap
        # and pull the running total *down*, buying headroom under the
        # cumulative cap for every member after it. CPython only rejects a
        # negative size on members whose payload it has to skip; a directory
        # or symlink header delivers one intact.
        if size < 0:
            raise ArchiveError(f"{self.kind} member size invalid: {name}")
        if size > self.max_member_bytes:
            raise ArchiveError(f"{self.kind} member too large: {name}")
        self.total_uncompressed += size
        if self.total_uncompressed > self.max_uncompressed_bytes:
            raise ArchiveError(
                f"{self.kind} uncompressed size too large "
                f"({self.total_uncompressed} bytes)"
            )


def _check_declared_sizes(
    members: list[tuple[str, int]],
    *,
    kind: str,
    max_members: int | None,
    max_member_bytes: int | None,
    max_uncompressed_bytes: int | None,
) -> None:
    """Apply the three caps to `(name, declared_uncompressed_size)` pairs."""
    budget = _DeclaredSizeBudget(
        kind=kind,
        max_members=max_members,
        max_member_bytes=max_member_bytes,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )
    for name, size in members:
        budget.add(name, size)


def check_zip_limits(
    zf: zipfile.ZipFile,
    *,
    kind: str = "package",
    max_members: int | None = None,
    max_member_bytes: int | None = None,
    max_uncompressed_bytes: int | None = None,
) -> None:
    """Reject a zip bomb from the central directory, before any member is read.

    ``infolist()`` is the zip's own index and costs nothing to walk -- it never
    touches a member's compressed payload -- so the whole list can be judged at
    once. The tar equivalent below cannot.
    """
    _check_declared_sizes(
        [(zi.filename, zi.file_size) for zi in zf.infolist()],
        kind=kind,
        max_members=max_members,
        max_member_bytes=max_member_bytes,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )


def check_tar_limits(
    tar: tarfile.TarFile,
    *,
    kind: str = "archive",
    max_members: int | None = None,
    max_member_bytes: int | None = None,
    max_uncompressed_bytes: int | None = None,
) -> None:
    """Reject a tar bomb from the member headers, before anything is written.

    A tar stores each member's size in its header and never yields more bytes
    than that, so the declared total bounds what an extraction can write.

    Unlike a zip, a tar has no index: the headers are interleaved with the
    payloads, so reaching header N+1 means walking past member N's data -- and
    for the ``r:gz`` uploads taOS accepts, walking past data means decompressing
    it. ``getmembers()`` would therefore inflate the whole archive before the
    first cap could fire, handing an attacker exactly the CPU the caps exist to
    deny. Stepping with ``next()`` and judging each header the moment it arrives
    means an offending member's payload is never decompressed.
    """
    budget = _DeclaredSizeBudget(
        kind=kind,
        max_members=max_members,
        max_member_bytes=max_member_bytes,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )
    while (member := tar.next()) is not None:
        budget.add(member.name, member.size)


def extract_tar_safely(
    tar: tarfile.TarFile,
    dest: Path,
    *,
    kind: str = "archive",
    max_members: int | None = None,
    max_member_bytes: int | None = None,
    max_uncompressed_bytes: int | None = None,
) -> None:
    """Size-check a tarball, then extract it under PEP 706's ``data`` filter.

    The filter blocks absolute paths, ``..`` traversal, links escaping `dest`
    and special files. A Python without it is refused outright rather than
    silently downgraded to an unsafe ``extractall`` -- same stance as
    ``desktop_rebuild.py``.
    """
    if not hasattr(tarfile, "data_filter"):
        raise ArchiveError(
            f"this Python lacks the path-safe tar filter (PEP 706); "
            f"refusing to extract {kind}"
        )
    check_tar_limits(
        tar,
        kind=kind,
        max_members=max_members,
        max_member_bytes=max_member_bytes,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )
    try:
        tar.extractall(dest, filter=tarfile.data_filter)
    except _FILTER_ERRORS as exc:
        raise ArchiveError(f"{kind} contains an unsafe member: {exc}") from exc


# Work folders sit next to the installed packages (same filesystem, so putting
# one in place is a rename). The leading dot keeps them out of reach: no
# package id may start with one.
_WORK_PREFIX = ".work-"
# Exactly the names made here. The version being replaced also carries the name
# of its folder, so that a start after a crash can put it back.
_WORK_NAME = re.compile(r"\.work-[0-9a-f]{32}(?:\.(?P<target>.+))?")


def _work_path(root: Path, target: str = "") -> Path:
    return root / f"{_WORK_PREFIX}{uuid.uuid4().hex}{'.' + target if target else ''}"


def _sync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _sync_tree(root: Path) -> None:
    """Write every file and folder below *root* to the disk itself."""
    for folder, _, files in os.walk(root):
        for name in files:
            path = Path(folder, name)
            if path.is_file() and not path.is_symlink():
                _sync(path)
        _sync(Path(folder))


def remove_folder(folder: Path) -> None:
    """Remove *folder* so that a crash leaves all of it or nothing of it."""
    if folder.exists():
        gone = _work_path(folder.parent)
        os.rename(folder, gone)
        shutil.rmtree(gone, ignore_errors=True)


@contextmanager
def staging_dir(root: Path) -> Iterator[Path]:
    """An empty folder under *root* to unpack and check a package in.

    Whatever is still there on exit is removed, so a refused package leaves
    nothing behind.
    """
    root.mkdir(parents=True, exist_ok=True)
    staged = _work_path(root)
    staged.mkdir()
    try:
        yield staged
    finally:
        shutil.rmtree(staged, ignore_errors=True)


def prepare_replacement(staged: Path, target: Path, *, keep: str | None = None) -> None:
    """Complete *staged*, on the disk, before anything installed is touched.

    *keep* names a subfolder of the installed package that holds the person's
    own data. It is carried over; a file the new package ships there wins.
    """
    if keep and (target / keep).is_dir():
        shipped = staged / keep
        merged = _work_path(staged)
        shutil.copytree(target / keep, merged, symlinks=True)
        if shipped.is_dir():
            shutil.copytree(shipped, merged, dirs_exist_ok=True)
            shutil.rmtree(shipped)
        merged.rename(shipped)
    _sync_tree(staged)


@contextmanager
def swapped_in(staged: Path, target: Path) -> Iterator[None]:
    """Put the prepared *staged* in the place of *target*; undo it if the body raises.

    Until the body is done, the old version waits under a name that says whose
    it is: :func:`sweep_work_dirs` puts it back if taOS stops before that.
    """
    root = target.parent
    previous = _work_path(root, target.name)
    had_previous = target.exists()
    if had_previous:
        os.rename(target, previous)
    try:
        os.rename(staged, target)
        _sync(root)
        yield
    except BaseException:
        remove_folder(target)
        if had_previous:
            os.rename(previous, target)
        _sync(root)
        raise
    if had_previous:
        remove_folder(previous)
        _sync(root)


@contextmanager
def put_in_place(staged: Path, target: Path, *, keep: str | None = None) -> Iterator[None]:
    """Both steps in one: prepare *staged*, then replace *target* with it."""
    prepare_replacement(staged, target, keep=keep)
    with swapped_in(staged, target):
        yield


@asynccontextmanager
async def off_loop(step: AbstractContextManager[None]) -> AsyncIterator[None]:
    """Use *step*, whose start and end write to the disk, without holding up
    other requests: both run in a thread, the body on the loop."""
    await asyncio.to_thread(step.__enter__)
    try:
        yield
    except BaseException:
        if not await asyncio.to_thread(step.__exit__, *sys.exc_info()):
            raise
    else:
        await asyncio.to_thread(step.__exit__, None, None, None)


def sweep_work_dirs(root: Path, is_registered: Callable[[str, Path], bool] | None = None) -> None:
    """Clear up what a crash left under *root*. Call at start-up only.

    A replacement that did not finish is taken back; other work folders are
    removed. Folders with any other name are not ours and stay.

    *is_registered* (name, folder) says that the installed folder is the version
    on record. Then the replacement had finished, and only its old copy goes.
    """
    if not root.is_dir():
        return
    found = [(p, m) for p in root.iterdir() if (m := _WORK_NAME.fullmatch(p.name))]
    # Newest first: only the last replacement can have been cut off.
    found.sort(key=lambda item: item[0].lstat().st_ctime_ns, reverse=True)
    settled: set[str] = set()
    for path, match in found:
        name = match["target"]
        if not name:
            shutil.rmtree(path, ignore_errors=True)
        elif name in settled:
            # Out of the reach of the next start, which would take it for an
            # unfinished update and put it in the place of the present version.
            aside = root / f".kept-{uuid.uuid4().hex}.{name}"
            os.rename(path, aside)
            logger.warning("%s: an older copy is kept as %s", name, aside)
        elif is_registered and (root / name).is_dir() and is_registered(name, root / name):
            remove_folder(path)
            settled.add(name)
        else:
            remove_folder(root / name)
            os.rename(path, root / name)
            settled.add(name)
            logger.warning("%s: an update did not finish, the version before it is back", name)
    if settled:
        _sync(root)


def unpack_members(zf: zipfile.ZipFile, staged: Path) -> None:
    """Write every file of *zf* below *staged*; refuse a path that leaves it."""
    base = staged.resolve()
    written: set[Path] = set()
    for member in zf.namelist():
        if member.endswith("/"):
            continue
        dest = (base / member).resolve()
        # dest must be a file strictly inside base -- reject traversals and
        # members that resolve to base itself (e.g. "." -> IsADirectoryError)
        if dest == base or not dest.is_relative_to(base):
            raise ArchiveError(f"unsafe path in package: {member}")
        # "a" and "./a" are one file: the second would replace what was checked.
        if dest in written:
            raise ArchiveError(f"two files with one name in package: {member}")
        written.add(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(zf.read(member))
