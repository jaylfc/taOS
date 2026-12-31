"""Files inside a shared folder, reached one directory descriptor at a time.

Every step below the folder's own directory is opened with O_NOFOLLOW, so the
path that was asked about is the path that is read or written: a link inside a
folder leads nowhere.
"""
from __future__ import annotations

import asyncio
import errno
import os
import secrets
import stat
from functools import partial
from pathlib import Path

from python_multipart.multipart import MultipartParser, parse_options_header

TEMP_PREFIX = ".taos-upload-"
DEFAULT_UPLOAD_MAX_BYTES = 2 * 1024 ** 3
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY


class UploadRefused(Exception):
    """An upload that cannot be stored; ``status`` is the HTTP answer."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def split_path(path) -> list[str] | None:
    """The parts of a relative path inside a folder, or None when it is not one."""
    text = str(path or "")
    if "\x00" in text or text.startswith("/"):
        return None
    parts = [part for part in text.split("/") if part]
    if any(part in (".", "..") or part.startswith(TEMP_PREFIX) for part in parts):
        return None
    return parts


def upload_limit() -> int:
    try:
        return int(os.environ["TAOS_SHARED_UPLOAD_MAX_BYTES"])
    except (KeyError, ValueError):
        return DEFAULT_UPLOAD_MAX_BYTES


def open_dir(root: Path, parts: list[str], *, create: bool = False) -> int:
    """A descriptor for the directory *parts* under *root*. Raises OSError.

    *root* itself may be a link (an owner can put a folder on another drive);
    nothing below it is followed.
    """
    fd = os.open(root, _DIR_FLAGS)
    try:
        for part in parts:
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                    _sync_folder(fd)
                except FileExistsError:
                    pass
            below = os.open(part, _DIR_FLAGS | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = below
    except BaseException:
        os.close(fd)
        raise
    return fd


def list_dir(root: Path, parts: list[str], *, with_folders: bool) -> list[dict]:
    """Plain files (and folders when asked), folders first. Links are not shown."""
    fd = open_dir(root, parts)
    entries = []
    try:
        for name in os.listdir(fd):
            if name.startswith(TEMP_PREFIX):
                continue
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except OSError:
                continue
            is_dir = stat.S_ISDIR(info.st_mode)
            if not (stat.S_ISREG(info.st_mode) or (is_dir and with_folders)):
                continue
            size = 0 if is_dir else info.st_size
            entries.append({
                "name": name, "path": "/".join([*parts, name]), "is_dir": is_dir,
                "size": size, "size_mb": round(size / (1024 * 1024), 4),
                "modified": info.st_mtime,
            })
    finally:
        os.close(fd)
    return sorted(entries, key=lambda e: (not e["is_dir"], e["name"].lower()))


def open_file(root: Path, parts: list[str]) -> tuple[int, os.stat_result]:
    """A read descriptor for one plain file. Raises OSError; the caller closes it."""
    if not parts:
        raise FileNotFoundError("")
    folder = open_dir(root, parts[:-1])
    try:
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    finally:
        os.close(folder)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise FileNotFoundError(parts[-1])
    return fd, info


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def _sync_folder(folder: int) -> None:
    """So the new name is still there after a power cut. Some drives cannot do this for a folder."""
    try:
        os.fsync(folder)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EBADF):
            raise


def _place(folder: int, temp: str, name: str, overwrite: bool) -> None:
    """Give the finished temporary file its name in one step. The caller has synced the file and syncs the
    folder. ``atomic_io`` works with paths; here the open folder is used, so no link can lead elsewhere."""
    if overwrite:
        os.replace(temp, name, src_dir_fd=folder, dst_dir_fd=folder)  # atomic-io-exempt: open folder, not a path; both synced
        return
    try:
        os.link(temp, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS):
            raise
        # A drive without hard links: claim the name first, then move onto it. Only there the name can be
        # seen empty for a moment.
        os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, dir_fd=folder))
        try:
            os.replace(temp, name, src_dir_fd=folder, dst_dir_fd=folder)  # atomic-io-exempt: open folder, not a path; both synced
        except BaseException:
            os.unlink(name, dir_fd=folder)
            raise


async def _in_thread(work, *args, undo=None):
    """``asyncio.to_thread`` that a cancelled caller waits for: the thread uses descriptors the caller closes.

    *undo* gets the result nobody will take any more.
    """
    job = asyncio.ensure_future(asyncio.to_thread(work, *args))
    try:
        return await asyncio.shield(job)
    except asyncio.CancelledError:
        while not job.done():
            try:
                await asyncio.wait({job})
            except asyncio.CancelledError:
                continue
        if not job.cancelled() and job.exception() is None and undo is not None:
            undo(job.result())
        raise


class _FilePart:
    """Collects the bytes and the name of the multipart field ``file``."""

    def __init__(self, boundary: bytes):
        self.filename: str | None = None
        self.chunks: list[bytes] = []
        self.complete = False
        self._field = self._value = b""
        self._disposition = b""
        self._wanted = False
        self.parser = MultipartParser(boundary, {
            "on_part_begin": self._begin, "on_header_field": self._header_field,
            "on_header_value": self._header_value, "on_header_end": self._header_end,
            "on_headers_finished": self._headers_done, "on_part_data": self._data,
            "on_part_end": self._part_end, "on_end": self._end,
        })

    def _begin(self) -> None:
        self._disposition = b""

    def _header_field(self, data: bytes, start: int, end: int) -> None:
        self._field += data[start:end]

    def _header_value(self, data: bytes, start: int, end: int) -> None:
        self._value += data[start:end]

    def _header_end(self) -> None:
        if self._field.lower() == b"content-disposition":
            self._disposition = self._value
        self._field = self._value = b""

    def _headers_done(self) -> None:
        _kind, options = parse_options_header(self._disposition)
        self._wanted = (self.filename is None and options.get(b"name") == b"file"
                        and b"filename" in options)
        if self._wanted:
            self.filename = options[b"filename"].decode("utf-8", "replace")

    def _data(self, data: bytes, start: int, end: int) -> None:
        if self._wanted:
            self.chunks.append(data[start:end])

    def _part_end(self) -> None:
        self._wanted = False

    def _end(self) -> None:
        self.complete = True


async def receive_upload(request, root: Path, parts: list[str], *,
                         overwrite: bool, safe_name) -> tuple[str, int]:
    """Stream the request's file into *parts* under *root*. Returns name and size.

    The bytes go to a temporary file in the target directory; the name appears
    only when the whole file has arrived.
    """
    _kind, options = parse_options_header(request.headers.get("content-type", ""))
    boundary = options.get(b"boundary")
    if not boundary:
        raise UploadRefused(400, "a multipart upload with a 'file' field is needed")
    limit = upload_limit()
    folder = await _in_thread(partial(open_dir, root, parts, create=True), undo=os.close)
    temp = TEMP_PREFIX + secrets.token_hex(16)
    out = None
    try:
        out = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                      0o666, dir_fd=folder)
        part = _FilePart(boundary)
        size = received = 0
        async for chunk in request.stream():
            received += len(chunk)
            try:
                part.parser.write(chunk)
            except ValueError:
                raise UploadRefused(400, "the upload is not valid multipart") from None
            size += sum(len(c) for c in part.chunks)
            # the second figure bounds what travels around the file itself
            if size > limit or received > limit + 1024 * 1024:
                raise UploadRefused(413, f"the file is larger than {limit} bytes")
            if part.chunks:
                data, part.chunks = b"".join(part.chunks), []
                await _in_thread(_write_all, out, data)
        if not part.complete or part.filename is None:
            raise UploadRefused(400, "a multipart upload with a 'file' field is needed")
        try:
            name = safe_name(part.filename)
        except ValueError:
            raise UploadRefused(400, "Invalid file name") from None
        if split_path(name) != [name]:
            raise UploadRefused(400, "Invalid file name")
        await _in_thread(os.fsync, out)
        try:
            await _in_thread(_place, folder, temp, name, overwrite)
        except (FileExistsError, IsADirectoryError):
            raise UploadRefused(409, f"'{name}' already exists") from None
        await _in_thread(_sync_folder, folder)
        return name, size
    except OSError as exc:
        if exc.errno in (errno.ENOSPC, errno.EDQUOT):
            raise UploadRefused(507, "the drive is full") from exc
        if exc.errno == errno.ENAMETOOLONG:
            raise UploadRefused(400, "Invalid file name") from exc
        raise
    finally:
        if out is not None:
            os.close(out)
        try:
            os.unlink(temp, dir_fd=folder)
        except FileNotFoundError:
            pass
        os.close(folder)
