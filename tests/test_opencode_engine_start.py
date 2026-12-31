"""taOS says "ready" only for a program that has run here, and a folder it may not use stops nothing else."""
from __future__ import annotations

import asyncio
import errno
import hashlib
import io
import os
import subprocess
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from tinyagentos import opencode_engine as oe
from tinyagentos import taos_agent_engine_api as api
from tinyagentos.installers import download_installer as di

GOOD = b"#!/bin/sh\necho 1.19.6\n"


def _archive(program: bytes) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        info = tarfile.TarInfo("opencode")
        info.size = len(program)
        tf.addfile(info, io.BytesIO(program))
    return buf.getvalue()


@pytest.fixture
def download(monkeypatch):
    """What the download brings: ``download.program``."""
    oe._reset_state_for_tests()
    monkeypatch.setattr(oe.platform, "system", lambda: "Linux")
    monkeypatch.setattr(oe.platform, "machine", lambda: "x86_64")
    srv = SimpleNamespace(program=GOOD, calls=0)

    async def fetch(_url, dest, _sha=None, **_kw):
        srv.calls += 1
        Path(dest).write_bytes(_archive(srv.program))
        return Path(dest)

    monkeypatch.setattr(oe, "download_file", fetch)
    return srv


async def _until(check):
    for _ in range(300):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not happen")


@pytest.mark.parametrize(("libc", "machine", "asset"), [
    ("glibc", "x86_64", "opencode-linux-x64-baseline.tar.gz"), ("glibc", "aarch64", "opencode-linux-arm64.tar.gz"),
    ("musl", "x86_64", "opencode-linux-x64-baseline-musl.tar.gz"), ("musl", "aarch64", "opencode-linux-arm64-musl.tar.gz"),
    ("", "x86_64", "opencode-linux-x64-baseline-musl.tar.gz"),    # what an older Python says on Alpine
])
def test_every_system_gets_the_program_made_for_it(monkeypatch, libc, machine, asset):
    monkeypatch.setattr(oe.platform, "system", lambda: "Linux")
    monkeypatch.setattr(oe.platform, "machine", lambda: machine)
    monkeypatch.setattr(oe.platform, "libc_ver", lambda: (libc, ""))
    assert oe._download_url().endswith(f"/v{oe.VERSION}/{asset}")
    assert len(oe._expected_sha256()) == 64


def test_the_four_programs_are_four_different_ones():
    assert len({sha for _name, sha in oe._ASSETS.values()}) == len({name for name, _sha in oe._ASSETS.values()}) == 4


def test_a_folder_from_a_system_with_the_other_library_is_not_ready(tmp_path, monkeypatch, download):
    monkeypatch.setattr(oe.platform, "libc_ver", lambda: ("glibc", "2.41"))
    own = oe.engine_path(tmp_path)
    own.parent.mkdir(parents=True)
    own.write_bytes(GOOD)
    own.chmod(0o700)
    assert oe._usable(oe.engine_path(tmp_path))
    monkeypatch.setattr(oe.platform, "libc_ver", lambda: ("", ""))
    assert not oe._usable(oe.engine_path(tmp_path))


@pytest.mark.asyncio
@pytest.mark.parametrize("program", [
    b"\x7fELF not for this machine", b"#!/no/such/loader\n", b"#!/bin/sh\necho 1.19.6\nexit 1\n", b"#!/bin/sh\necho 2.7.0\n",
])
async def test_a_program_that_does_not_start_is_never_ready(tmp_path, download, program):
    download.program = program
    app_state = SimpleNamespace(data_dir=tmp_path, _background_tasks=set())
    oe.start_engine_background(app_state)
    await _until(lambda: oe.engine_state()["state"] == "failed")
    assert oe.engine_state()["reason"] == "broken"
    assert "does not start on this computer" in api.engine_message(oe.engine_state())
    assert list(oe.engine_path(tmp_path).parent.iterdir()) == []
    await _until(lambda: app_state.taos_opencode_engine_task.done())      # not the same download again and again
    download.program = GOOD
    assert api.trigger_engine_repair(app_state)["started"] is True
    await _until(lambda: oe.engine_state()["state"] == "ready")
    assert download.calls == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("trouble", [
    subprocess.TimeoutExpired("opencode", 60), OSError(errno.EAGAIN, "no process free"), OSError(errno.ENOMEM, "no memory"),
    OSError(errno.EMFILE, "too many open files"), OSError(errno.ETXTBSY, "still open"),
])
async def test_a_busy_computer_is_not_a_broken_program(tmp_path, monkeypatch, download, trouble):
    """The program could not even be tried: taOS says so and tries again by itself, unlike after "broken"."""
    real, busy = oe.subprocess.run, [True]

    def run(*a, **kw):
        if busy[0]:
            raise trouble
        return real(*a, **kw)

    monkeypatch.setattr(oe.subprocess, "run", run)
    monkeypatch.setattr(oe.time, "sleep", lambda _s: None)
    monkeypatch.setattr(oe, "_RETRY_DELAYS", (0.3,))
    app_state = SimpleNamespace(data_dir=tmp_path, _background_tasks=set())
    oe.start_engine_background(app_state)
    await _until(lambda: oe.engine_state()["state"] == "failed")
    assert oe.engine_state()["reason"] == "busy"
    assert "too busy" in api.engine_message(oe.engine_state())
    assert not oe.engine_path(tmp_path).exists()
    busy[0] = False
    await _until(lambda: oe.engine_state()["state"] == "ready")       # nobody pressed Repair


@pytest.mark.asyncio
@pytest.mark.skipif(os.geteuid() == 0, reason="root may enter every folder")
async def test_a_folder_taos_may_not_enter_does_not_stop_the_controller(tmp_path, download):
    engines = tmp_path / "engines"
    engines.mkdir()
    engines.chmod(0)
    app_state = SimpleNamespace(data_dir=tmp_path, _background_tasks=set())
    try:
        oe.start_engine_background(app_state)          # the controller's start calls exactly this
        await _until(lambda: oe.engine_state()["state"] == "failed")
        assert oe.engine_state()["reason"] == "access"
        assert "not allowed to write" in api.engine_message(oe.engine_state())
        assert download.calls == 0
    finally:
        engines.chmod(0o700)
    assert api.trigger_engine_repair(app_state)["started"] is True
    await _until(lambda: oe.engine_state()["state"] == "ready")


@pytest.mark.asyncio
@pytest.mark.skipif(os.geteuid() == 0, reason="root may list every folder")
async def test_a_chat_goes_on_when_old_versions_cannot_be_removed(tmp_path, download):
    own = await oe.ensure_engine(tmp_path)
    folder = own.parent.parent
    folder.chmod(0o300)                                # may be entered, not listed
    try:
        await oe.note_answer(SimpleNamespace(data_dir=tmp_path), SimpleNamespace(program=str(own)))
    finally:
        folder.chmod(0o700)
    assert oe.engine_state()["state"] == "ready"


class _Answer:
    def __init__(self, chunks, headers):
        self.status_code, self.headers, self._chunks, self.sent = 200, headers, chunks, 0

    def raise_for_status(self):
        pass

    async def aiter_bytes(self, chunk_size):
        for chunk in self._chunks:
            self.sent += len(chunk)
            yield chunk


@pytest.fixture
def web(monkeypatch):
    """httpx without a net; the address check is not what is tested here."""
    def serve(chunks, headers=None):
        answer = _Answer(chunks, headers or {})

        class Client:
            def __init__(self, **_kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_exc):
                pass

            def build_request(self, *_a, **_kw):
                return None

            async def send(self, _request, stream):
                return answer

        monkeypatch.setattr(di.httpx, "AsyncClient", Client)
        monkeypatch.setattr(di, "_ssrf_guard", lambda _url: "192.0.2.1")
        monkeypatch.setattr(di, "_pin_url", lambda url, _ip: (url, "example.org"))
        return answer
    return serve


@pytest.mark.asyncio
async def test_a_download_ends_where_it_gets_too_large(tmp_path, web):
    answer = web([b"1234"] * 1000)
    with pytest.raises(ValueError, match="too large"):
        await di.download_file("https://example.org/x", tmp_path / "x", max_bytes=8)
    assert answer.sent == 12                           # the third piece was one too many, no fourth was read
    assert not (tmp_path / "x").exists()


@pytest.mark.asyncio
async def test_a_size_announced_too_large_is_not_even_begun(tmp_path, web):
    answer = web([b"1234"] * 3, {"content-length": "12"})
    with pytest.raises(ValueError, match="too large"):
        await di.download_file("https://example.org/x", tmp_path / "x", max_bytes=8)
    assert answer.sent == 0


@pytest.mark.asyncio
async def test_exactly_the_allowed_size_is_fine(tmp_path, web):
    web([b"1234"] * 2)
    got = await di.download_file("https://example.org/x", tmp_path / "x", hashlib.sha256(b"12341234").hexdigest(), max_bytes=8)
    assert got.read_bytes() == b"12341234"


@pytest.mark.asyncio
async def test_the_engine_asks_for_that_limit(tmp_path, monkeypatch):
    seen = {}

    async def fetch(_url, dest, _sha=None, **kw):
        seen.update(kw)

    monkeypatch.setattr(oe, "download_file", fetch)
    await oe._fetch("https://example.org/x", tmp_path / "x", "0")
    assert seen["max_bytes"] == oe._MAX_DOWNLOAD_BYTES
