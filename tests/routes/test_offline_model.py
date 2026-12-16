"""Offline model (LFM3 1.7B on-device): GET/PUT /api/system/offline-model.

The helper runs start/stop through passwordless sudo and status without it;
the PUT is session-only admin (the host local token and agent tokens are
refused).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

import tinyagentos.routes.offline_model as om


def _fake_proc(returncode: int = 0, out: bytes = b"") -> MagicMock:
    proc = MagicMock()
    proc.returncode = returncode
    proc.communicate = AsyncMock(return_value=(out, b""))
    return proc


def _helper_cmd(mock_exec) -> tuple[str, ...]:
    return tuple(str(arg) for arg in mock_exec.call_args.args)


async def _member_client(app) -> AsyncClient:
    auth_mgr = app.state.auth
    invite_code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite("member", invite_code, "Test Member", "", "memberpass123")
    member = auth_mgr.find_user("member")
    token = auth_mgr.create_session(user_id=member["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
    )


async def _make_available(app, tmp_path, monkeypatch) -> tuple[Path, Path]:
    """Point the route at a fake helper + metadata and init the settings store."""
    helper = tmp_path / "taos-llm"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    helper.chmod(0o755)
    metadata = tmp_path / "lfm3-1.7b.json"
    metadata.write_text(
        '{"name": "LFM3 1.7B", "licence": "Apache-2.0", '
        '"licence_note": "distributable", "performance_note": "runs on-device"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(om, "HELPER_PATH", helper)
    monkeypatch.setattr(om, "METADATA_PATH", metadata)
    # A start job left on app.state by an earlier test must not leak into this one.
    app.state.offline_start = None
    store = app.state.desktop_settings
    if store._db is None:
        await store.init()
    return helper, metadata


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_unavailable_when_helper_missing(client, app, monkeypatch, tmp_path):
    monkeypatch.setattr(om, "HELPER_PATH", tmp_path / "no-such-helper")
    monkeypatch.setattr(om, "METADATA_PATH", tmp_path / "no-such-meta")
    resp = await client.get("/api/system/offline-model")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is False
    assert data["enabled"] is False
    assert data["running"] is False
    assert data["licence_note"] == ""
    assert data["performance_note"] == ""


@pytest.mark.asyncio
async def test_get_unavailable_when_metadata_missing(client, app, monkeypatch, tmp_path):
    helper = tmp_path / "taos-llm"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(om, "HELPER_PATH", helper)
    monkeypatch.setattr(om, "METADATA_PATH", tmp_path / "no-such-meta")
    resp = await client.get("/api/system/offline-model")
    assert resp.status_code == 200
    assert resp.json()["available"] is False


# ---------------------------------------------------------------------------
# Status mapping
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_maps_status_fields(client, app, tmp_path, monkeypatch):
    await _make_available(app, tmp_path, monkeypatch)
    fake = _fake_proc(
        0,
        b'{"running": true, "healthy": true, "model": "LFM3 1.7B", "port": 7835}',
    )
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=fake,
    ):
        resp = await client.get("/api/system/offline-model")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is True
    assert data["enabled"] is False
    assert data["running"] is True
    assert data["healthy"] is True
    assert data["model"] == "LFM3 1.7B (on this phone, offline)"
    assert data["licence"] == "Apache-2.0"
    assert data["licence_note"] == "distributable"
    assert data["performance_note"] == "runs on-device"


# ---------------------------------------------------------------------------
# Enable / disable
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_enable_runs_sudo_start_and_stores_pref(client, app, tmp_path, monkeypatch):
    helper, _ = await _make_available(app, tmp_path, monkeypatch)
    fake = _fake_proc(0, b'{"running": true, "healthy": true, "model": "LFM3 1.7B"}')
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=fake,
    ) as mock_exec:
        resp = await client.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code == 200, resp.text
    assert _helper_cmd(mock_exec) == ("sudo", "-n", str(helper), "start")
    data = resp.json()
    assert data["status"] == "enabled"
    assert data["running"] is True
    store = app.state.desktop_settings
    prefs = await store.get_preference("user", "offline_model")
    assert prefs == {"enabled": True}


@pytest.mark.asyncio
async def test_disable_runs_stop(client, app, tmp_path, monkeypatch):
    helper, _ = await _make_available(app, tmp_path, monkeypatch)
    fake = _fake_proc(0, b'{"running": false}')
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=fake,
    ) as mock_exec:
        resp = await client.put("/api/system/offline-model", json={"enabled": False})
    assert resp.status_code == 200, resp.text
    assert _helper_cmd(mock_exec) == ("sudo", "-n", str(helper), "stop")
    data = resp.json()
    assert data["status"] == "disabled"
    store = app.state.desktop_settings
    prefs = await store.get_preference("user", "offline_model")
    assert prefs == {"enabled": False}


# ---------------------------------------------------------------------------
# Start failure -> 502
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_start_exit_one_is_502_with_helper_message(client, app, tmp_path, monkeypatch):
    await _make_available(app, tmp_path, monkeypatch)
    fake = _fake_proc(1, b"helper: the NPU is busy")
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=fake,
    ):
        resp = await client.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"] == "helper: the NPU is busy"


@pytest.mark.asyncio
async def test_start_other_non_zero_is_502(client, app, tmp_path, monkeypatch):
    await _make_available(app, tmp_path, monkeypatch)
    fake = _fake_proc(127, b"")
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=fake,
    ):
        resp = await client.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code == 502, resp.text


# ---------------------------------------------------------------------------
# Background start: the first start (model download) outlives the PUT
# ---------------------------------------------------------------------------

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
    import asyncio
    await _make_available(app, tmp_path, monkeypatch)

    async def no_result(job, store):
        return None  # finished without recording anything

    monkeypatch.setattr(om, "_start_job", no_result)
    resp = await client.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"] == om.PLAIN_START_ERROR


@pytest.mark.asyncio
async def test_accept_failure_returns_the_raw_text_as_details(client, app, tmp_path, monkeypatch):
    await _make_licensed(app, tmp_path, monkeypatch)
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(1, b"sudo: a password is required\nline two"),
    ):
        resp = await client.post(ACCEPT_URL, json=_ok_body())
    assert resp.status_code == 502, resp.text
    assert resp.json()["details"] == "sudo: a password is required\nline two"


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

@pytest.mark.asyncio
async def test_member_session_refused(client, app):
    mc = await _member_client(app)
    try:
        resp = await mc.put("/api/system/offline-model", json={"enabled": True})
    finally:
        await mc.aclose()
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_local_token_refused(client, app):
    token = app.state.auth.get_local_token()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        resp = await c.put(
            "/api/system/offline-model",
            json={"enabled": True},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_agent_token_refused(client, app):
    token = app.state.auth.mint_agent_local_token("helper")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        resp = await c.put(
            "/api/system/offline-model",
            json={"enabled": True},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_no_auth_refused(client, app):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        resp = await c.put("/api/system/offline-model", json={"enabled": True})
    assert resp.status_code in (401, 403), resp.text


# ---------------------------------------------------------------------------
# Licence acceptance: POST /api/system/offline-model/accept-licence
# ---------------------------------------------------------------------------

ACCEPT_URL = "/api/system/offline-model/accept-licence"
SHA = "a" * 64


async def _make_licensed(app, tmp_path, monkeypatch):
    helper, metadata = await _make_available(app, tmp_path, monkeypatch)
    metadata.write_text(
        '{"id": "lfm3-1.7b", "name": "LFM3 1.7B", "licence": "LFM Open License",'
        ' "licence_version": "1.0", "url": "https://example.invalid/m.gguf",'
        f' "sha256": "{SHA}", "licence_note": "read it", "performance_note": "p"}}',
        encoding="utf-8",
    )
    lic = app.state.license_acceptances
    if lic._db is None:
        await lic.init()
    return helper


def _ok_body(**kw):
    body = {"model_id": "lfm3-1.7b", "sha256": SHA}
    body.update(kw)
    return body


async def _acceptances(app):
    cur = await app.state.license_acceptances._db.execute(
        "SELECT * FROM license_acceptances"
    )
    return await cur.fetchall()


@pytest.mark.asyncio
async def test_accept_refuses_non_owner_with_owner_control(client, app, tmp_path, monkeypatch):
    await _make_licensed(app, tmp_path, monkeypatch)
    mc = await _member_client(app)
    try:
        with patch(
            "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
            return_value=_fake_proc(0, b"accepted"),
        ) as mock_exec:
            refused = await mc.post(ACCEPT_URL, json=_ok_body())
            assert refused.status_code == 403, refused.text
            assert mock_exec.call_count == 0
            ok = await client.post(ACCEPT_URL, json=_ok_body())
            assert ok.status_code == 200, ok.text
            assert mock_exec.call_count == 1
    finally:
        await mc.aclose()


@pytest.mark.asyncio
async def test_accept_refuses_agent_and_local_token(client, app, tmp_path, monkeypatch):
    await _make_licensed(app, tmp_path, monkeypatch)
    for token in (app.state.auth.get_local_token(), app.state.auth.mint_agent_local_token("helper")):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post(ACCEPT_URL, json=_ok_body(), headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"model_id": "lfm3-1.7b", "sha256": "b" * 64},
    {"model_id": "other-model", "sha256": SHA},
    {"model_id": "lfm3-1.7b"},
    {},
])
async def test_accept_mismatch_is_409_and_does_not_run(client, app, tmp_path, monkeypatch, body):
    await _make_licensed(app, tmp_path, monkeypatch)
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(0, b"accepted"),
    ) as mock_exec:
        resp = await client.post(ACCEPT_URL, json=body)
        assert resp.status_code == 409, resp.text
        assert mock_exec.call_count == 0
        control = await client.post(ACCEPT_URL, json=_ok_body())
        assert control.status_code == 200, control.text
    assert len(await _acceptances(app)) == 1


@pytest.mark.asyncio
async def test_accept_404_when_unavailable(client, app, monkeypatch, tmp_path):
    monkeypatch.setattr(om, "HELPER_PATH", tmp_path / "none")
    monkeypatch.setattr(om, "METADATA_PATH", tmp_path / "none2")
    resp = await client.post(ACCEPT_URL, json=_ok_body())
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["has space", "-leadingdash", "a" * 65, "semi;colon", ""])
async def test_accept_bad_account_name_is_400_without_helper(client, app, tmp_path, monkeypatch, bad):
    await _make_licensed(app, tmp_path, monkeypatch)
    real = app.state.auth.session_user

    def fake(token, **kw):
        user = real(token, **kw)
        return {**user, "username": bad} if user else user

    monkeypatch.setattr(app.state.auth, "session_user", fake)
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(0, b"accepted"),
    ) as mock_exec:
        resp = await client.post(ACCEPT_URL, json=_ok_body())
        assert resp.status_code == 400, resp.text
        assert mock_exec.call_count == 0
    assert await _acceptances(app) == []
    monkeypatch.setattr(app.state.auth, "session_user", real)
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(0, b"accepted"),
    ):
        assert (await client.post(ACCEPT_URL, json=_ok_body())).status_code == 200


@pytest.mark.asyncio
async def test_accept_records_and_runs_helper_through_sudo(client, app, tmp_path, monkeypatch):
    helper = await _make_licensed(app, tmp_path, monkeypatch)
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(0, b"licence accepted"),
    ) as mock_exec:
        resp = await client.post(ACCEPT_URL, json=_ok_body())
    assert resp.status_code == 200, resp.text
    name = app.state.auth.session_user(client.cookies.get("taos_session"))["username"]
    assert _helper_cmd(mock_exec) == ("sudo", "-n", str(helper), "accept", "--by", name)
    rows = await _acceptances(app)
    assert len(rows) == 1
    row = dict(rows[0])
    assert row["license_name"] == "LFM Open License"
    assert row["license_version"] == "1.0"
    assert row["username"] == name
    assert row["accepted_at"]
    assert resp.json()["accepted"] is True


@pytest.mark.asyncio
async def test_accept_reports_helper_failure_and_sudo_refusal(client, app, tmp_path, monkeypatch):
    await _make_licensed(app, tmp_path, monkeypatch)
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(2, b"bad name"),
    ):
        resp = await client.post(ACCEPT_URL, json=_ok_body())
    assert resp.status_code == 502, resp.text
    assert resp.json()["exit_code"] == 2
    assert "bad name" in resp.json()["error"]
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(1, b"sudo: a password is required"),
    ):
        resp = await client.post(ACCEPT_URL, json=_ok_body())
    assert resp.status_code == 502, resp.text
    assert "sudo" in resp.json()["error"].lower()
    # Only the helper's first line reaches the client; the rest stays in the log.
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(2, b"bad name\nTraceback (most recent call last):\n  internal detail"),
    ):
        resp = await client.post(ACCEPT_URL, json=_ok_body())
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"] == "bad name"


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [True, False])
async def test_get_reports_licence_fields(client, app, tmp_path, monkeypatch, flag):
    await _make_licensed(app, tmp_path, monkeypatch)
    out = ('{"running": false, "healthy": false, "licence_accepted": %s}' % str(flag).lower()).encode()
    with patch(
        "tinyagentos.routes.offline_model.asyncio.create_subprocess_exec",
        return_value=_fake_proc(0, out),
    ):
        data = (await client.get("/api/system/offline-model")).json()
    assert data["licence"] == "LFM Open License"
    assert data["licence_version"] == "1.0"
    assert data["licence_accepted"] is flag
    assert data["model_id"] == "lfm3-1.7b"
    assert data["sha256"] == SHA
