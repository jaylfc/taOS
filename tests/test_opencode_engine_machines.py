"""The agent's engine on other machines, on a stalled line and beside a program that was here before."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from tinyagentos import opencode_engine as oe
from tinyagentos import opencode_runtime as ocr
from tinyagentos import taos_agent_engine_api as api

pytestmark = pytest.mark.no_opencode_spawn_guard


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    oe._reset_state_for_tests()
    monkeypatch.delenv("TAOS_OPENCODE_BIN", raising=False)
    monkeypatch.setattr(ocr, "_opencode_candidate_paths", lambda: [])
    monkeypatch.setattr(ocr.shutil, "which", lambda _name: None)


def _program(path: Path, says: str = "1.19.6") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho '{says}'\n")
    path.chmod(0o755)
    return path


def _machine(monkeypatch, system: str, machine: str) -> None:
    monkeypatch.setattr(oe.platform, "system", lambda: system)
    monkeypatch.setattr(oe.platform, "machine", lambda: machine)


@pytest.mark.asyncio
async def test_a_mac_never_gets_the_linux_program(tmp_path, monkeypatch):
    _machine(monkeypatch, "Darwin", "x86_64")
    with pytest.raises(RuntimeError, match="unsupported"):
        await oe.ensure_engine(tmp_path)
    assert oe.engine_state()["reason"] == "unsupported"


def test_a_data_folder_from_another_machine_is_not_ready(tmp_path, monkeypatch):
    _machine(monkeypatch, "Linux", "x86_64")
    _program(oe.engine_path(tmp_path))
    assert ocr.resolve_opencode_binary(tmp_path)
    _machine(monkeypatch, "Linux", "aarch64")
    assert ocr.resolve_opencode_binary(tmp_path) is None
    assert not oe._usable(oe.engine_path(tmp_path))


@pytest.mark.asyncio
async def test_a_download_that_stops_is_given_up(tmp_path, monkeypatch):
    _machine(monkeypatch, "Linux", "x86_64")
    monkeypatch.setattr(oe, "_STALLED_AFTER", 0.05)
    ended = []

    async def stalls(url, dest, sha=None, *, on_progress=None, **kw):
        Path(dest).write_bytes(b"part")
        try:
            await asyncio.sleep(60)
        finally:
            ended.append(True)

    monkeypatch.setattr(oe, "download_file", stalls)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(oe.ensure_engine(tmp_path), 5)
    assert oe.engine_state() == {"state": "failed", "reason": "network", "percent": None}
    assert ended == [True]                                         # nothing goes on behind our back
    assert list(oe.engine_path(tmp_path).parent.iterdir()) == []


@pytest.mark.asyncio
async def test_a_slow_line_is_not_given_up(tmp_path, monkeypatch):
    monkeypatch.setattr(oe, "_STALLED_AFTER", 0.3)

    async def slow(url, dest, sha=None, *, on_progress=None, **kw):
        for n in range(10):
            await asyncio.sleep(0.05)
            on_progress(n, 10)

    monkeypatch.setattr(oe, "download_file", slow)
    await oe._fetch("http://127.0.0.1:9/x", tmp_path / "x", "0")
    assert oe.engine_state()["percent"] == 90


@pytest.mark.asyncio
async def test_a_program_that_cannot_work_is_never_started(tmp_path, monkeypatch):
    wrong = _program(tmp_path / "bin" / "opencode", "2.7.0")
    monkeypatch.setattr(ocr.shutil, "which", lambda _name: str(wrong))
    started = []

    async def start(*args, **kw):
        started.append(args[0])
        raise FileNotFoundError(args[0])

    monkeypatch.setattr(ocr.asyncio, "create_subprocess_exec", start)
    server = _server(tmp_path)
    with pytest.raises(ocr.OpenCodeBinaryNotFoundError):
        await server.ensure_running(deadline_s=0.05, poll_s=0.01)
    assert started == []


def _server(tmp_path):
    return ocr.OpenCodeServer(ocr.OpenCodeServerConfig(
        home=str(tmp_path / "home"), port=5999, server_password=None, litellm_base_url="http://127.0.0.1:1/v1",
        litellm_key="k", model_ids=["m"], data_dir=tmp_path))


@pytest.mark.asyncio
async def test_a_start_remembers_which_program_answered(tmp_path, monkeypatch):
    own = _program(oe.engine_path(tmp_path))
    old = _program(tmp_path / "engines" / "opencode" / "1.18.0" / "opencode")

    async def start(*_args, **_kw):
        return SimpleNamespace(pid=1, returncode=None)

    async def healthy():
        return True

    monkeypatch.setattr(ocr.asyncio, "create_subprocess_exec", start)
    server = _server(tmp_path)
    monkeypatch.setattr(server, "_health_check", healthy)
    await server.ensure_running(deadline_s=1, poll_s=0.01)
    assert server.program == str(own)
    await oe.note_answer(_app_state(tmp_path), server)
    assert not old.exists()


def _app_state(tmp_path):
    return SimpleNamespace(data_dir=tmp_path)


def test_a_failed_download_does_not_hide_a_working_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "system_agent_framework", lambda _state: api.FRAMEWORK_OPENCODE)
    oe._set_state("failed", reason="network")
    assert api.engine_state_payload(_app_state(tmp_path))["engine"]["state"] == "failed"
    monkeypatch.setenv("TAOS_OPENCODE_BIN", str(_program(tmp_path / "own" / "opencode")))
    assert api.engine_state_payload(_app_state(tmp_path)) == {
        "engine": {"state": "ready", "reason": None, "percent": None}, "message": "The agent is ready."}
    assert oe.engine_state()["reason"] == "network"                # Repair and the next try still know


@pytest.mark.asyncio
@pytest.mark.parametrize("own_copy", [True, False])
async def test_old_versions_go_only_after_the_new_copy_itself_answered(tmp_path, monkeypatch, own_copy):
    old = _program(tmp_path / "engines" / "opencode" / "1.18.0" / "opencode")
    new = _program(oe.engine_path(tmp_path))
    server = SimpleNamespace(program=str(new if own_copy else old))
    await oe.note_answer(_app_state(tmp_path), server)
    assert old.exists() is not own_copy
    assert new.exists()
