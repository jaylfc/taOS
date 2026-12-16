"""Offline model: owner licence acceptance (POST accept-licence). Split from test_offline_model.py."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

import tinyagentos.routes.offline_model as om
from tests.routes.test_offline_model import _fake_proc, _helper_cmd, _make_available, _member_client  # noqa: F401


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
