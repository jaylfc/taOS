"""Cluster SSO: a paired cluster node vouches for a linked local account and the
home controller issues a normal session for it (tsk-fmz7xa).

Each test names a refusal or an issue the controller must make. They drive the
real routes and middleware through the shared three-controller harness, plus the
local SSO socket service for the ``remote=`` op.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from helpers.device_link_harness import (
    admin_client,
    bearer_client,
    close_mesh,
    link,
    make_mesh,
)
from tinyagentos.auth import AuthManager
from tinyagentos.desktop_sso import DesktopSessionService

SSO_PATH = "/api/cluster/sso/issue"
DOMAIN_SSO_ISSUE = "taos-device-link-sso-issue-v1"
# The issued session is bound to this User-Agent (routes/cluster_sso.py);
# validate_session only accepts it when the caller sends the same UA. Pinned
# here as a literal so this test file does not import the route module (which
# keeps the RED run a clean set of assertion failures, not a collection error).
SSO_UA = "taOS-cluster-sso/1"
ME = os.getuid()


@pytest_asyncio.fixture
async def mesh3(tmp_path):
    nodes, mesh, http_client = await make_mesh(tmp_path)
    try:
        yield (*nodes, mesh)
    finally:
        await close_mesh(nodes, http_client)


async def _outbound_token(sender, peer_did) -> str:
    row = await sender.app.state.device_link._get_peer_raw(peer_did)
    return row["outbound_token"]


def _sign_vouch(sender, *, username, recipient_did, domain=DOMAIN_SSO_ISSUE) -> dict:
    dl = sender.app.state.device_link
    return dl.sign_envelope(
        domain=domain,
        payload={"username": username},
        recipient_did=recipient_did,
    )


async def _issue(receiver, token, envelope) -> "httpx.Response":
    async with bearer_client(receiver, token) as c:
        return await c.post(SSO_PATH, json=envelope)


# --------------------------------------------------------------------------
# Issue: a paired node vouching for a linked local account
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_paired_node_vouches_for_a_linked_user_and_gets_a_working_session(mesh3):
    a, b, _c, _m = mesh3
    _a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    env = _sign_vouch(a, username="admin", recipient_did=b.app.state.device_link.device_id)
    r = await _issue(b, tok, env)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["username"] == "admin"
    assert body["session"]
    assert body["expires_in"] > 0
    admin = b.app.state.auth.find_user("admin")
    assert b.app.state.auth.validate_session(body["session"], user_agent=SSO_UA) == admin["id"]


@pytest.mark.asyncio
async def test_an_unpaired_node_gets_401(mesh3):
    a, b, _c, _m = mesh3
    env = _sign_vouch(a, username="admin", recipient_did=b.app.state.device_link.device_id)
    r = await _issue(b, "x" * 40, env)
    assert r.status_code == 401, r.text
    assert r.json()["error"] == "invalid_peer_token"


@pytest.mark.asyncio
async def test_an_unlinked_user_gets_403(mesh3):
    a, b, _c, _m = mesh3
    _a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    env = _sign_vouch(a, username="ghost", recipient_did=b.app.state.device_link.device_id)
    r = await _issue(b, tok, env)
    assert r.status_code == 403, r.text
    assert r.json()["error"] == "unlinked_user"


@pytest.mark.asyncio
async def test_a_forged_envelope_gets_401_and_a_wrong_domain_gets_403(mesh3):
    a, b, _c, _m = mesh3
    _a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    recipient = b.app.state.device_link.device_id

    forged = _sign_vouch(a, username="admin", recipient_did=recipient)
    forged["sig"] = base64.urlsafe_b64encode(b"spoof-not-a-signature").decode().rstrip("=")
    r = await _issue(b, tok, forged)
    assert r.status_code == 401, r.text
    assert r.json()["error"] == "invalid_signature"

    tampered = _sign_vouch(a, username="admin", recipient_did=recipient)
    tampered["payload"]["username"] = "someone-else"
    r = await _issue(b, tok, tampered)
    assert r.status_code == 401, r.text
    assert r.json()["error"] == "invalid_signature"

    wrong_domain = _sign_vouch(
        a, username="admin", recipient_did=recipient, domain="taos-device-link-notifications-v1"
    )
    r = await _issue(b, tok, wrong_domain)
    assert r.status_code == 403, r.text
    assert r.json()["error"] == "wrong_domain"


# --------------------------------------------------------------------------
# Revocation: unpairing, and the owner signing out at home
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unpairing_a_node_revokes_its_sessions_and_blocks_new_ones(mesh3):
    a, b, _c, _m = mesh3
    a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    env = _sign_vouch(a, username="admin", recipient_did=b.app.state.device_link.device_id)
    issued = (await _issue(b, tok, env)).json()["session"]
    admin = b.app.state.auth.find_user("admin")
    assert b.app.state.auth.validate_session(issued, user_agent=SSO_UA) == admin["id"]

    # Unpair the node on the home controller: the node is peer a_did on b.
    async with admin_client(b) as owner:
        rv = await owner.post(f"/api/settings/device-link/peers/{a_did}/revoke")
        assert rv.status_code == 200, rv.text
    assert b.app.state.auth.validate_session(issued, user_agent=SSO_UA) is None

    r = await _issue(b, tok, env)
    assert r.status_code == 403, r.text
    assert r.json()["error"] == "peer_revoked"


@pytest.mark.asyncio
async def test_owner_signing_out_at_home_revokes_node_issued_sessions(mesh3):
    a, b, _c, _m = mesh3
    _a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    env = _sign_vouch(a, username="admin", recipient_did=b.app.state.device_link.device_id)
    issued = (await _issue(b, tok, env)).json()["session"]
    admin = b.app.state.auth.find_user("admin")
    assert b.app.state.auth.validate_session(issued, user_agent=SSO_UA) == admin["id"]

    async with admin_client(b) as owner:
        lo = await owner.post("/auth/logout")
        assert lo.status_code in (200, 303), lo.text
    assert b.app.state.auth.validate_session(issued, user_agent=SSO_UA) is None


@pytest.mark.asyncio
async def test_renewal_replaces_the_previous_session(mesh3):
    a, b, _c, _m = mesh3
    _a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    recipient = b.app.state.device_link.device_id
    first = (await _issue(b, tok, _sign_vouch(a, username="admin", recipient_did=recipient))).json()["session"]
    second = (await _issue(b, tok, _sign_vouch(a, username="admin", recipient_did=recipient))).json()["session"]
    assert first != second
    admin = b.app.state.auth.find_user("admin")
    assert b.app.state.auth.validate_session(first, user_agent=SSO_UA) is None
    assert b.app.state.auth.validate_session(second, user_agent=SSO_UA) == admin["id"]


# --------------------------------------------------------------------------
# Audit: every issue and every refusal is on the record
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_every_issue_and_refusal_is_audited(mesh3):
    a, b, _c, _m = mesh3
    _a_did, b_did = await link(a, b)
    tok = await _outbound_token(a, b_did)
    recipient = b.app.state.device_link.device_id
    await _issue(b, tok, _sign_vouch(a, username="admin", recipient_did=recipient))
    await _issue(b, tok, _sign_vouch(a, username="ghost", recipient_did=recipient))
    rows = await b.app.state.sso.list_audit(limit=50)
    issued = [r for r in rows if r["outcome"] == "issued" and r["username"] == "admin"]
    refused = [r for r in rows if r["outcome"] == "refused"]
    assert issued, rows
    assert issued[0]["node_did"] == _a_did
    assert refused, rows
    assert any(r["refusal_code"] == "unlinked_user" for r in refused)


# --------------------------------------------------------------------------
# Local side: the SSO socket gains a remote= request (item 2)
# --------------------------------------------------------------------------


def _socket_env():
    d = Path(tempfile.mkdtemp(prefix="sso-remote"))
    d.chmod(0o755)
    data = d / "data"
    data.mkdir()
    auth = AuthManager(data)
    auth.setup_user("admin", "Alice", "a@example.test", "pw-alice-1234")
    return d, auth


async def _ask(sock: Path, req: dict) -> dict:
    import asyncio

    r, w = await asyncio.open_unix_connection(str(sock))
    w.write(json.dumps(req).encode() + b"\n")
    await w.drain()
    out = json.loads(await r.readline())
    w.close()
    return out


async def _socket_service(d: Path, auth, links_text: str, **kw) -> DesktopSessionService:
    links = d / "account-links"
    links.write_text(links_text)
    links.chmod(0o644)
    svc = DesktopSessionService(
        auth, links, d / "s.sock", trusted_uid=ME, peer_uid_fn=lambda s: ME, **kw
    )
    await svc.start()
    return svc


@pytest.mark.asyncio
async def test_socket_remote_op_asks_the_home_controller():
    d, auth = _socket_env()
    try:
        seen: list[tuple[str, str]] = []

        async def fake_issuer(username: str, url: str) -> dict:
            seen.append((username, url))
            return {"session": "remote-session-1", "expires_in": 3600, "username": username}

        svc = await _socket_service(d, auth, f"{ME} admin\n", remote_issuer=fake_issuer)
        out = await _ask(svc.socket_path, {"op": "session", "remote": "http://pi.ts.net"})
        assert out["session"] == "remote-session-1"
        assert out["username"] == "admin"
        assert seen == [("admin", "http://pi.ts.net")]
        await svc.stop()
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.mark.asyncio
async def test_socket_remote_op_refuses_an_unlinked_uid_without_calling_out():
    d, auth = _socket_env()
    try:
        calls: list[tuple[str, str]] = []

        async def fake_issuer(username: str, url: str) -> dict:
            calls.append((username, url))
            return {"session": "x"}

        svc = await _socket_service(d, auth, "", remote_issuer=fake_issuer)
        out = await _ask(svc.socket_path, {"op": "session", "remote": "http://pi.ts.net"})
        assert out == {"error": "unlinked"}
        assert calls == []
        await svc.stop()
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.mark.asyncio
async def test_socket_remote_op_without_an_issuer_is_refused():
    d, auth = _socket_env()
    try:
        svc = await _socket_service(d, auth, f"{ME} admin\n")
        out = await _ask(svc.socket_path, {"op": "session", "remote": "http://pi.ts.net"})
        assert out == {"error": "remote_unavailable"}
        await svc.stop()
    finally:
        shutil.rmtree(d, ignore_errors=True)