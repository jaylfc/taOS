"""Offline model: background first start (progress, caps, reaping). Split from test_offline_model.py."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import tinyagentos.routes.offline_model as om
from tests.routes.test_offline_model import _fake_proc, _helper_cmd, _make_available, _member_client  # noqa: F401


def _gated_proc(release, out: bytes, returncode: int = 0) -> MagicMock:
    async def communicate():
        await release.wait()
        return out, b""

    proc = MagicMock()
    proc.returncode = returncode
    proc.communicate = communicate
    proc.terminate = MagicMock()
    proc.kill = MagicMock()
    proc.wait = AsyncMock(return_value=0)
    return proc


def _dispatch(start_proc):
    """Route `start` to the gated proc and every other helper call to a fast one."""
    calls = []

    async def fake(*args, **kw):
        calls.append(tuple(str(a) for a in args))
        if "start" in args:
            return start_proc
        return _fake_proc(0, b'{"running": false, "healthy": false, "model": ""}')

    fake.calls = calls
    return fake


async def _settle(client, want_not="downloading"):
    import asyncio
    for _ in range(100):
        data = (await client.get("/api/system/offline-model")).json()
        if data["state"] != want_not:
            return data
        await asyncio.sleep(0.02)
    raise AssertionError("job never finished")


@pytest.mark.asyncio
async def test_slow_start_is_tracked_across_requests_and_reports_progress(client, app, tmp_path, monkeypatch):
    import asyncio
    _, metadata = await _make_available(app, tmp_path, monkeypatch)
    partial = tmp_path / "model.gguf.part"
    partial.write_bytes(b"x" * 250)
    metadata.write_text(
        '{"name": "LFM3 1.7B", "licence": "Apache-2.0", "size_bytes": 1000, '
        f'"partial_path": "{partial}"}}', encoding="utf-8")
    monkeypatch.setattr(om, "PUT_WAIT", 0.05)
    release = asyncio.Event()
    proc = _gated_proc(release, b'{"running": true, "healthy": true, "model": "LFM3 1.7B"}')
    with patch("tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
               side_effect=(fake := _dispatch(proc))):
        resp = await client.put("/api/system/offline-model", json={"enabled": True})
        assert resp.status_code == 202, resp.text
        assert resp.json()["status"] == "starting"
        data = (await client.get("/api/system/offline-model")).json()
        assert data["state"] == "downloading"
        assert data["progress"] == 25
        assert data["enabled"] is False
        # a second PUT while one runs does not start another helper
        resp2 = await client.put("/api/system/offline-model", json={"enabled": True})
        assert resp2.status_code == 202
        assert len([c for c in fake.calls if "start" in c]) == 1
        # stop is refused while starting
        resp3 = await client.put("/api/system/offline-model", json={"enabled": False})
        assert resp3.status_code == 409
        release.set()
        data = await _settle(client)
    assert data["state"] == "idle"
    assert data["enabled"] is True
    proc.terminate.assert_not_called()


@pytest.mark.asyncio
async def test_background_start_failure_surfaces_through_get(client, app, tmp_path, monkeypatch):
    import asyncio
    await _make_available(app, tmp_path, monkeypatch)
    monkeypatch.setattr(om, "PUT_WAIT", 0.05)
    release = asyncio.Event()
    proc = _gated_proc(release, b"taos-llm: disk full while downloading", returncode=1)
    with patch("tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
               side_effect=_dispatch(proc)):
        resp = await client.put("/api/system/offline-model", json={"enabled": True})
        assert resp.status_code == 202
        release.set()
        data = await _settle(client)
    assert data["state"] == "failed"
    assert data["enabled"] is False
    assert data["start_error"]["message"] == om.PLAIN_START_ERROR
    assert data["start_error"]["details"] == "taos-llm: disk full while downloading"


@pytest.mark.asyncio
async def test_progress_is_indeterminate_without_a_readable_partial_file(client, app, tmp_path, monkeypatch):
    import asyncio
    await _make_available(app, tmp_path, monkeypatch)
    monkeypatch.setattr(om, "PUT_WAIT", 0.05)
    release = asyncio.Event()
    proc = _gated_proc(release, b"{}")
    with patch("tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
               side_effect=_dispatch(proc)):
        await client.put("/api/system/offline-model", json={"enabled": True})
        data = (await client.get("/api/system/offline-model")).json()
        release.set()
        await _settle(client)
    assert data["state"] == "downloading"
    assert data["progress"] is None


@pytest.mark.asyncio
async def test_job_is_not_cut_by_the_short_cap_and_timeout_terminates(client, app, tmp_path, monkeypatch):
    import asyncio
    await _make_available(app, tmp_path, monkeypatch)
    monkeypatch.setattr(om, "START_TIMEOUT", 0.01)
    monkeypatch.setattr(om, "FIRST_START_TIMEOUT", 0.2)
    monkeypatch.setattr(om, "PUT_WAIT", 0.05)
    release = asyncio.Event()  # never set: the helper hangs
    proc = _gated_proc(release, b"{}")
    with patch("tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
               side_effect=_dispatch(proc)):
        await client.put("/api/system/offline-model", json={"enabled": True})
        await asyncio.sleep(0.1)  # past START_TIMEOUT, inside FIRST_START_TIMEOUT
        proc.terminate.assert_not_called()
        data = await _settle(client)
    assert data["state"] == "failed"
    proc.terminate.assert_called_once()


@pytest.mark.asyncio
async def test_cancelled_start_job_leaves_get_failed_not_500(client, app, tmp_path, monkeypatch):
    import asyncio
    await _make_available(app, tmp_path, monkeypatch)

    async def hangs(args, *a, **k):
        if args[0] != "start":
            return 0, '{"running": false, "healthy": false, "model": ""}'
        await asyncio.Event().wait()

    monkeypatch.setattr(om, "_run_helper", hangs)
    monkeypatch.setattr(om, "PUT_WAIT", 0.05)
    resp = await client.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code == 202, resp.text
    task = app.state.offline_start["task"]
    task.cancel()  # what shutdown does
    await asyncio.wait({task})
    assert task.cancelled()
    resp = await client.get("/api/system/offline-model")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["state"] == "failed"
    assert data["start_error"]["message"] == om.PLAIN_START_ERROR
    assert data["start_error"]["details"]  # never None, never a KeyError


@pytest.mark.asyncio
async def test_failed_state_with_no_result_does_not_500(client, app, tmp_path, monkeypatch):
    import asyncio
    await _make_available(app, tmp_path, monkeypatch)
    done = asyncio.get_running_loop().create_future()
    done.set_result(None)
    app.state.offline_start = {"task": done, "result": None}
    resp = await client.get("/api/system/offline-model")
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "failed"
    assert resp.json()["start_error"]["details"] == ""


@pytest.mark.asyncio
async def test_helper_that_ignores_terminate_is_killed_and_reaped(tmp_path, monkeypatch):
    import asyncio
    monkeypatch.setattr(om, "REAP_TIMEOUT", 0.05)
    release = asyncio.Event()  # communicate never returns
    proc = _gated_proc(release, b"")
    proc.returncode = None  # a real asyncio process has no returncode while it runs
    waits = []

    async def wait():
        waits.append(1)
        if proc.kill.call_count == 0:
            await asyncio.sleep(10)  # SIGTERM is ignored: cannot be reaped yet
        proc.returncode = -9
        return -9

    proc.wait = wait

    async def fake(*a, **k):
        return proc

    monkeypatch.setattr(om.asyncio, "create_subprocess_exec", fake)
    rc, out = await om._run_helper(["start"], timeout=0.05)
    assert rc == 124
    proc.terminate.assert_called_once()
    proc.kill.assert_called_once()
    assert len(waits) == 2  # waited after terminate, and again after kill


@pytest.mark.asyncio
async def test_cancelling_the_helper_call_still_kills_and_reaps_the_child(monkeypatch):
    """A CancelledError during the wait (shutdown) must not leave the helper running."""
    import asyncio
    monkeypatch.setattr(om, "REAP_TIMEOUT", 0.05)
    release = asyncio.Event()
    proc = _gated_proc(release, b"")
    proc.returncode = None
    reaped = []

    async def wait():
        reaped.append(1)
        proc.returncode = -9
        return -9

    proc.wait = wait

    async def fake(*a, **k):
        return proc

    monkeypatch.setattr(om.asyncio, "create_subprocess_exec", fake)
    task = asyncio.create_task(om._run_helper(["start"], timeout=60))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    proc.kill.assert_called_once()
    assert reaped, "the killed helper was never waited for"


@pytest.mark.asyncio
async def test_put_with_a_job_that_left_no_result_is_a_plain_502(client, app, tmp_path, monkeypatch):
    await _make_available(app, tmp_path, monkeypatch)

    async def no_result(job, store):
        return None  # finished without recording anything

    monkeypatch.setattr(om, "_start_job", no_result)
    resp = await client.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"] == om.PLAIN_START_ERROR


@pytest.mark.asyncio
async def test_later_start_with_model_present_keeps_the_short_cap(client, app, tmp_path, monkeypatch):
    """The model file is on disk, so a hung start must not hold the switch for 20 minutes."""
    import asyncio
    _, metadata = await _make_available(app, tmp_path, monkeypatch)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"x")
    metadata.write_text(
        '{"name": "LFM3 1.7B", "licence": "Apache-2.0", '
        f'"model_path": "{model}"}}', encoding="utf-8")
    monkeypatch.setattr(om, "START_TIMEOUT", 0.05)
    monkeypatch.setattr(om, "FIRST_START_TIMEOUT", 30.0)
    monkeypatch.setattr(om, "PUT_WAIT", 5.0)
    proc = _gated_proc(asyncio.Event(), b"{}")  # hangs
    with patch("tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
               side_effect=_dispatch(proc)):
        resp = await client.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code == 502, resp.text
    proc.terminate.assert_called_once()


@pytest.mark.asyncio
async def test_first_start_with_model_absent_gets_the_long_cap(client, app, tmp_path, monkeypatch):
    import asyncio
    _, metadata = await _make_available(app, tmp_path, monkeypatch)
    metadata.write_text(
        '{"name": "LFM3 1.7B", "licence": "Apache-2.0", '
        f'"model_path": "{tmp_path / "absent.gguf"}"}}', encoding="utf-8")
    monkeypatch.setattr(om, "START_TIMEOUT", 0.01)
    monkeypatch.setattr(om, "FIRST_START_TIMEOUT", 30.0)
    monkeypatch.setattr(om, "PUT_WAIT", 0.15)
    proc = _gated_proc(asyncio.Event(), b"{}")
    with patch("tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
               side_effect=_dispatch(proc)):
        resp = await client.put("/api/system/offline-model", json={"enabled": True})
        assert resp.status_code == 202, resp.text  # still running past START_TIMEOUT
        proc.terminate.assert_not_called()
        app.state.offline_start["task"].cancel()


@pytest.mark.asyncio
async def test_float_size_bytes_is_accepted(client, app, tmp_path, monkeypatch):
    _, metadata = await _make_available(app, tmp_path, monkeypatch)
    metadata.write_text('{"name": "LFM3 1.7B", "size_bytes": 1e9}', encoding="utf-8")
    with patch("tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
               return_value=_fake_proc(0, b"{}")):
        data = (await client.get("/api/system/offline-model")).json()
    assert data["size_bytes"] == 1_000_000_000


# ---------------------------------------------------------------------------
# Auth: signed-in admin session only
# ---------------------------------------------------------------------------
