from __future__ import annotations

import asyncio
import hashlib
import io
import os
import tarfile
from types import SimpleNamespace
from pathlib import Path

import pytest

from tinyagentos import opencode_engine as oe
from tinyagentos import taos_agent_engine_api as api


def _tar_bytes(entries: list[tuple[str, bytes | None, dict]]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data, meta in entries:
            info = tarfile.TarInfo(name)
            if meta.get("link"):
                info.type = meta["type"]
                info.linkname = meta["link"]
                info.size = 0
                tf.addfile(info)
                continue
            payload = data or b""
            info.size = len(payload)
            info.mode = meta.get("mode", 0o755)
            tf.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def _good_archive(binary: bytes = b"#!/bin/sh\necho 1.19.6\n") -> bytes:
    return _tar_bytes([("opencode", binary, {"mode": 0o755})])


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def engine_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(oe, "_download_url", lambda: "http://127.0.0.1:9/opencode.tar.gz")
    monkeypatch.setattr(oe, "_expected_sha256", lambda: _sha256(_good_archive()))
    # reset global state
    oe._reset_state_for_tests()
    return data_dir


class TestEnsureEngine:
    @pytest.mark.asyncio
    async def test_wrong_hash_leaves_nothing_behind(self, engine_env, monkeypatch):
        """Bad checksum must not leave a runnable binary behind."""
        data_dir = engine_env
        archive = _good_archive()
        monkeypatch.setattr(oe, "_expected_sha256", lambda: "0" * 64)

        async def fake_download(url, dest, expected_sha256=None, **kw):
            Path(dest).write_bytes(archive)
            if expected_sha256 and _sha256(archive) != expected_sha256:
                Path(dest).unlink(missing_ok=True)
                raise ValueError("SHA256 mismatch")
            return Path(dest)

        monkeypatch.setattr(oe, "download_file", fake_download)
        with pytest.raises(Exception):
            await oe.ensure_engine(data_dir)
        target = oe.engine_path(data_dir)
        assert not target.exists()
        leftovers = list(target.parent.glob("*")) if target.parent.exists() else []
        assert leftovers == []
        st = oe.engine_state()
        assert st["state"] == "failed"
        assert st["reason"] == "damaged"

    @pytest.mark.asyncio
    async def test_rejects_path_traversal_member(self, engine_env, monkeypatch):
        data_dir = engine_env
        archive = _tar_bytes([("../opencode", b"x", {"mode": 0o755})])
        monkeypatch.setattr(oe, "_expected_sha256", lambda: _sha256(archive))

        async def fake_download(url, dest, expected_sha256=None, **kw):
            Path(dest).write_bytes(archive)
            return Path(dest)

        monkeypatch.setattr(oe, "download_file", fake_download)
        with pytest.raises(Exception):
            await oe.ensure_engine(data_dir)
        assert not oe.engine_path(data_dir).exists()
        assert oe.engine_state()["reason"] == "damaged"

    @pytest.mark.asyncio
    async def test_rejects_link_member(self, engine_env, monkeypatch):
        data_dir = engine_env
        archive = _tar_bytes([("opencode", None, {"link": "/etc/passwd", "type": tarfile.SYMTYPE})])
        monkeypatch.setattr(oe, "_expected_sha256", lambda: _sha256(archive))

        async def fake_download(url, dest, expected_sha256=None, **kw):
            Path(dest).write_bytes(archive)
            return Path(dest)

        monkeypatch.setattr(oe, "download_file", fake_download)
        with pytest.raises(Exception):
            await oe.ensure_engine(data_dir)
        assert not oe.engine_path(data_dir).exists()

    @pytest.mark.asyncio
    async def test_rejects_missing_member(self, engine_env, monkeypatch):
        data_dir = engine_env
        archive = _tar_bytes([("other", b"x", {"mode": 0o755})])
        monkeypatch.setattr(oe, "_expected_sha256", lambda: _sha256(archive))

        async def fake_download(url, dest, expected_sha256=None, **kw):
            Path(dest).write_bytes(archive)
            return Path(dest)

        monkeypatch.setattr(oe, "download_file", fake_download)
        with pytest.raises(Exception):
            await oe.ensure_engine(data_dir)
        assert not oe.engine_path(data_dir).exists()
        assert oe.engine_state()["reason"] == "damaged"

    @pytest.mark.asyncio
    async def test_two_callers_one_download(self, engine_env, monkeypatch):
        data_dir = engine_env
        archive = _good_archive()
        monkeypatch.setattr(oe, "_expected_sha256", lambda: _sha256(archive))
        calls = {"n": 0}
        started = asyncio.Event()
        release = asyncio.Event()

        async def fake_download(url, dest, expected_sha256=None, **kw):
            calls["n"] += 1
            started.set()
            await release.wait()
            Path(dest).write_bytes(archive)
            return Path(dest)

        monkeypatch.setattr(oe, "download_file", fake_download)
        t1 = asyncio.create_task(oe.ensure_engine(data_dir))
        await started.wait()
        t2 = asyncio.create_task(oe.ensure_engine(data_dir))
        await asyncio.sleep(0)
        release.set()
        r1 = await t1
        r2 = await t2
        assert calls["n"] == 1
        assert r1 == oe.engine_path(data_dir)
        assert r2 == oe.engine_path(data_dir)
        assert oe.engine_path(data_dir).exists()

    @pytest.mark.asyncio
    async def test_stop_mid_download_next_start_works(self, engine_env, monkeypatch):
        data_dir = engine_env
        archive = _good_archive()
        monkeypatch.setattr(oe, "_expected_sha256", lambda: _sha256(archive))
        calls = {"n": 0}

        async def flaky_download(url, dest, expected_sha256=None, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                # simulate partial: write nothing, raise
                raise RuntimeError("interrupted")
            Path(dest).write_bytes(archive)
            return Path(dest)

        monkeypatch.setattr(oe, "download_file", flaky_download)
        with pytest.raises(Exception):
            await oe.ensure_engine(data_dir)
        assert not oe.engine_path(data_dir).exists()
        # next start works
        oe._reset_state_for_tests()
        result = await oe.ensure_engine(data_dir)
        assert result == oe.engine_path(data_dir)
        assert result.exists()
        assert calls["n"] == 2

    @pytest.mark.asyncio
    async def test_no_room(self, engine_env, monkeypatch):
        data_dir = engine_env
        monkeypatch.setattr(oe, "_free_bytes", lambda path: 10 * 1024 * 1024)
        called = {"n": 0}

        async def fake_download(*a, **kw):
            called["n"] += 1

        monkeypatch.setattr(oe, "download_file", fake_download)
        with pytest.raises(Exception):
            await oe.ensure_engine(data_dir)
        assert called["n"] == 0
        assert not oe.engine_path(data_dir).exists()
        st = oe.engine_state()
        assert st["state"] == "failed"
        assert st["reason"] == "room"

    @pytest.mark.asyncio
    async def test_existing_engine_returns_at_once(self, engine_env, monkeypatch):
        data_dir = engine_env
        target = oe.engine_path(data_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"ok")
        os.chmod(target, 0o700)
        called = {"n": 0}

        async def fake_download(*a, **kw):
            called["n"] += 1

        monkeypatch.setattr(oe, "download_file", fake_download)
        got = await oe.ensure_engine(data_dir)
        assert got == target
        assert called["n"] == 0

    @pytest.mark.asyncio
    async def test_unsupported_machine(self, tmp_path, monkeypatch):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        oe._reset_state_for_tests()
        monkeypatch.setattr(oe.platform, "machine", lambda: "mips64")
        with pytest.raises(Exception):
            await oe.ensure_engine(data_dir)
        st = oe.engine_state()
        assert st["state"] == "failed"
        assert st["reason"] == "unsupported"


async def _until(check):
    for _ in range(300):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not happen")


class TestInTheBackground:
    """The task beside the controller, with the chat and Repair on top of it."""

    @pytest.fixture
    def app_state(self, engine_env):
        return SimpleNamespace(data_dir=engine_env, _background_tasks=set())

    @pytest.fixture
    def server(self, monkeypatch):
        """Stands in for the download: `fail` decides, `go` holds it back."""
        srv = SimpleNamespace(calls=0, fail=False, go=asyncio.Event())
        srv.go.set()

        async def download(url, dest, expected_sha256=None, *, on_progress=None, **kw):
            srv.calls += 1
            await srv.go.wait()
            if srv.fail:
                raise ConnectionError("connection lost")
            Path(dest).write_bytes(_good_archive())
            return Path(dest)

        monkeypatch.setattr(oe, "download_file", download)
        return srv

    @pytest.mark.asyncio
    async def test_the_chat_answers_at_once_while_it_downloads(self, app_state, server):
        server.go.clear()
        first = api.engine_missing_response(app_state)
        assert first["code"] == "engine_missing"
        assert first["engine"]["state"] == "downloading"
        assert "getting ready" in first["error"]
        await _until(lambda: server.calls == 1)
        assert api.engine_missing_response(app_state)["engine"]["state"] == "downloading"
        assert api.trigger_engine_repair(app_state)["started"] is False
        server.go.set()
        await _until(lambda: oe.engine_state()["state"] == "ready")
        assert server.calls == 1
        assert os.access(oe.engine_path(app_state.data_dir), os.X_OK)

    @pytest.mark.asyncio
    async def test_repair_ends_the_pause_after_a_failure(self, app_state, server):
        server.fail = True
        oe.start_engine_background(app_state)
        await _until(lambda: oe.engine_state()["state"] == "failed")
        said = api.engine_missing_response(app_state)
        assert "Check the internet connection" in said["error"]
        await asyncio.sleep(0.05)
        assert server.calls == 1                         # a chat does not hammer the download
        server.fail = False
        assert api.trigger_engine_repair(app_state)["started"] is True
        await _until(lambda: oe.engine_state()["state"] == "ready")
        assert server.calls == 2
        assert len(app_state._background_tasks) <= 1     # the sleeping task went on, no second one

    @pytest.mark.asyncio
    async def test_it_tries_again_by_itself(self, app_state, server, monkeypatch):
        monkeypatch.setattr(oe, "_RETRY_DELAYS", (0,))
        server.fail = True
        oe.start_engine_background(app_state)
        await _until(lambda: oe.engine_state()["state"] == "failed")
        server.fail = False
        await _until(lambda: oe.engine_state()["state"] == "ready")

    @pytest.mark.asyncio
    async def test_the_old_version_stays_until_the_new_one_has_answered(self, app_state, server):
        old = app_state.data_dir / "engines" / "opencode" / "1.18.0"
        old.mkdir(parents=True)
        oe.start_engine_background(app_state)
        await _until(lambda: oe.engine_state()["state"] == "ready")
        assert old.is_dir()
        oe.note_engine_healthy(app_state.data_dir)
        assert not old.exists()
        assert oe.engine_path(app_state.data_dir).is_file()

    @pytest.mark.asyncio
    async def test_another_harness_fetches_nothing_and_shows_nothing(self, app_state, server, monkeypatch):
        monkeypatch.setattr(api, "system_agent_framework", lambda _state: "claude_code")
        oe._set_state("failed", reason="network")
        api.start_engine_if_used(app_state)
        await asyncio.sleep(0.02)
        assert server.calls == 0
        assert api.engine_state_payload(app_state) == {
            "engine": {"state": "idle", "reason": None, "percent": None}, "message": ""}

    def test_every_reason_has_a_plain_sentence(self):
        for reason in ("network", "room", "damaged", "unsupported", None):
            said = api.engine_message({"state": "failed", "reason": reason, "percent": None})
            assert said and "opencode" not in said.lower() and "curl" not in said.lower()
