"""Node sign-in service (tsk-4j6xcg): the worker-side socket.

Drives the real service over a real unix socket (private tmp path) against the
real hub app through an ASGI transport. The peer uid and the account lookup are
injected; everything else is the shipped code path.
"""
from __future__ import annotations

import asyncio
import json
import socket
from pathlib import Path

import httpx
import pytest

import pytest_asyncio

from _short_socket_dir import short_socket_dir
from helpers.device_link_harness import init_node_full
from helpers.two_nodes import close_node
from test_cluster_sso_node import NODE_UA, _answer, _link_decisions, _pair, _valid
from tinyagentos.worker.pairing import save_signing_key

HUB = "http://pi"


@pytest_asyncio.fixture
async def pi(tmp_path):
    node = await init_node_full("pi", tmp_path / "pi")
    if getattr(node.app.state.cluster_pairing, "_db", None) is None:
        await node.app.state.cluster_pairing.init()
    try:
        yield node
    finally:
        await close_node(node)


def _svc_cls():
    # Imported inside the tests so a missing module is N failed, not a collection error.
    from tinyagentos.worker.node_signin import NodeSigninService

    return NodeSigninService


def _sock_dir() -> Path:
    # AF_UNIX paths are short: a private short dir, never the live /run/taos-sso.
    return short_socket_dir("nsi-")


async def _ask(path: Path, req: dict) -> dict:
    reader, writer = await asyncio.open_unix_connection(str(path))
    writer.write(json.dumps(req).encode() + b"\n")
    await writer.drain()
    line = await reader.readline()
    writer.close()
    return json.loads(line)


async def _service(pi, tmp_path, *, uid=1000, account="jay", key=True, name="taosdesktop"):
    state = tmp_path / "state"
    if key:
        save_signing_key(state, await _pair(pi, name))
    d = _sock_dir()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=pi.asgi), base_url=HUB)
    svc = _svc_cls()(
        HUB, name, state, d / "desktop-sso.sock",
        peer_uid_fn=lambda _s: uid,
        account_fn=lambda u: account,
        http_client=client,
    )
    await svc.start()
    return svc, client


async def _stop(svc, client):
    await svc.stop()
    await client.aclose()


@pytest.mark.asyncio
async def test_paired_and_approved_the_socket_returns_a_hub_session(pi, tmp_path):
    svc, client = await _service(pi, tmp_path)
    try:
        first = await _ask(svc.socket_path, {"op": "session", "kind": "desktop"})
        assert first == {"error": "pending_approval"} or first.get("error") == "pending_approval"
        dec = (await _link_decisions(pi))[0]
        assert "jay" in dec["question"] and "1000" in dec["question"]
        await _answer(pi, dec["id"], "approve")
        out = await _ask(svc.socket_path, {"op": "session", "kind": "desktop"})
        assert out.get("session"), out
        assert out["base_url"] == HUB
        assert out["user_agent"] == NODE_UA
        assert out["username"] == "admin"
        assert _valid(pi, out["session"]) == pi.owner_user_id
    finally:
        await _stop(svc, client)


@pytest.mark.asyncio
@pytest.mark.parametrize("uid,account", [(0, "root"), (999, "svc"), (65534, "nobody"), (100000, "ct"), (1000, None)])
async def test_non_person_uids_are_refused_locally(pi, tmp_path, uid, account):
    svc, client = await _service(pi, tmp_path, uid=uid, account=account)
    try:
        out = await _ask(svc.socket_path, {"op": "session"})
        assert out == {"error": "unlinked"}
        assert await _link_decisions(pi) == []
    finally:
        await _stop(svc, client)


@pytest.mark.asyncio
async def test_an_unpaired_node_says_unpaired(pi, tmp_path):
    svc, client = await _service(pi, tmp_path, key=False)
    try:
        assert await _ask(svc.socket_path, {"op": "session"}) == {"error": "unpaired"}
    finally:
        await _stop(svc, client)


@pytest.mark.asyncio
async def test_a_revoked_node_says_unpaired(pi, tmp_path):
    from helpers.device_link_harness import admin_client

    svc, client = await _service(pi, tmp_path)
    try:
        async with admin_client(pi) as owner:
            await owner.post("/api/cluster/workers/taosdesktop/revoke")
        assert await _ask(svc.socket_path, {"op": "session"}) == {"error": "unpaired"}
    finally:
        await _stop(svc, client)


@pytest.mark.asyncio
async def test_release_ends_this_uids_session_on_the_hub(pi, tmp_path):
    svc, client = await _service(pi, tmp_path)
    try:
        await _ask(svc.socket_path, {"op": "session"})
        await _answer(pi, (await _link_decisions(pi))[0]["id"], "approve")
        out = await _ask(svc.socket_path, {"op": "session"})
        assert _valid(pi, out["session"]) == pi.owner_user_id
        assert await _ask(svc.socket_path, {"op": "release"}) == {"ok": True}
        assert _valid(pi, out["session"]) is None
    finally:
        await _stop(svc, client)


@pytest.mark.asyncio
async def test_a_live_socket_is_never_stolen_and_a_stale_one_is_replaced(tmp_path):
    d = _sock_dir()
    path = d / "desktop-sso.sock"
    live = await asyncio.start_unix_server(lambda r, w: w.close(), path=str(path))
    try:
        svc = _svc_cls()(HUB, "n", tmp_path, path, peer_uid_fn=lambda s: 1000, account_fn=lambda u: "x")
        with pytest.raises(RuntimeError):
            await svc.start()
        assert path.is_socket()
    finally:
        live.close()
        await live.wait_closed()
    # A stale socket file (nobody listening) is replaced.
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    if path.exists():
        path.unlink()
    stale.bind(str(path))
    stale.close()
    svc = _svc_cls()(HUB, "n", tmp_path, path, peer_uid_fn=lambda s: 1000, account_fn=lambda u: "x")
    await svc.start()
    try:
        assert await _ask(path, {"op": "nope"}) == {"error": "bad_request"}
    finally:
        await svc.stop()


@pytest.mark.asyncio
async def test_another_persons_uid_on_the_same_node_gets_no_session(pi, tmp_path):
    """A real person-range uid with a login shell that is not linked gets no
    session, even after the owner's own uid was approved."""
    svc, client = await _service(pi, tmp_path, uid=1000, account="jay")
    try:
        await _ask(svc.socket_path, {"op": "session"})
        await _answer(pi, (await _link_decisions(pi))[0]["id"], "approve")
        assert (await _ask(svc.socket_path, {"op": "session"})).get("session")
        svc._peer_uid = lambda _s: 1001
        svc._account = lambda u: "guest"
        out = await _ask(svc.socket_path, {"op": "session"})
        assert out == {"error": "pending_approval"}
    finally:
        await _stop(svc, client)
