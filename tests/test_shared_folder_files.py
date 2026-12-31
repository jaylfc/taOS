"""What an upload leaves on the drive when something goes wrong half way."""
from __future__ import annotations

import asyncio
import errno
import os
import threading
from types import SimpleNamespace

import pytest

from tinyagentos import shared_folder_files as files


def test_a_drive_without_hard_links_keeps_no_empty_file_after_a_failure(tmp_path, monkeypatch):
    (tmp_path / "temp").write_bytes(b"all of it")
    folder = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)

    def no_link(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "no links here")

    def broken(*args, **kwargs):
        raise OSError(errno.EIO, "drive error")

    monkeypatch.setattr(files.os, "link", no_link)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(files.os, "replace", broken)
            with pytest.raises(OSError, match="drive error"):
                files._place(folder, "temp", "name.txt", overwrite=False)
        assert os.listdir(tmp_path) == ["temp"]
        files._place(folder, "temp", "name.txt", overwrite=False)  # control
        assert (tmp_path / "name.txt").read_bytes() == b"all of it"
        (tmp_path / "temp").write_bytes(b"second")
        with pytest.raises(FileExistsError):
            files._place(folder, "temp", "name.txt", overwrite=False)
        assert (tmp_path / "name.txt").read_bytes() == b"all of it"
    finally:
        os.close(folder)


def test_a_new_directory_is_synced_into_the_one_above_it(tmp_path, monkeypatch):
    synced, real = [], os.fsync
    monkeypatch.setattr(files.os, "fsync", lambda fd: (synced.append(os.fstat(fd).st_ino), real(fd)))
    os.close(files.open_dir(tmp_path, ["a", "b"], create=True))
    assert synced == [tmp_path.stat().st_ino, (tmp_path / "a").stat().st_ino]
    os.close(files.open_dir(tmp_path, ["a", "b"], create=True))
    assert len(synced) == 2


@pytest.mark.asyncio
async def test_a_cancelled_upload_closes_nothing_a_thread_still_uses(tmp_path, monkeypatch):
    started, go_on, seen = threading.Event(), threading.Event(), []

    def slow_write(fd, data):
        started.set()
        go_on.wait(10)
        try:
            os.fstat(fd)
            seen.append("open")
        except OSError:
            seen.append("closed")

    monkeypatch.setattr(files, "_write_all", slow_write)

    async def stream():
        yield (b'--zz\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nbytes')
        await asyncio.sleep(30)

    request = SimpleNamespace(headers={"content-type": "multipart/form-data; boundary=zz"}, stream=stream)
    upload = asyncio.ensure_future(files.receive_upload(
        request, tmp_path, [], overwrite=False, safe_name=str))
    assert await asyncio.to_thread(started.wait, 10)
    upload.cancel()
    await asyncio.sleep(0.1)
    go_on.set()
    with pytest.raises(asyncio.CancelledError):
        await upload
    while not seen:
        await asyncio.sleep(0.01)
    assert seen == ["open"]
    assert os.listdir(tmp_path) == []
