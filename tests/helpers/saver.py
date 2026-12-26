"""Shared by the screensaver access tests (tsk-ygd2aw): one hub with the real
app and middleware, a paired worker computer, and two people."""
from __future__ import annotations

import json
import secrets

from httpx import ASGITransport, AsyncClient

from helpers.device_link_harness import admin_client, close_node_full, init_node_full
from taos_test_csrf import csrf_event_hooks
from tinyagentos.worker.pairing import sign_request_headers

UID = 1000
NODE_SAVER = "/api/cluster/sso/node-saver"
SETTINGS = "/api/settings/cluster-sso/savers"


async def make_hub(tmp_path):
    hub = await init_node_full("pi", tmp_path / "pi")
    pairing = hub.app.state.cluster_pairing
    if getattr(pairing, "_db", None) is None:
        await pairing.init()
    return hub


close_hub = close_node_full


async def pair(hub, name: str = "taosdesktop", kind: str | None = None) -> bytes:
    store = hub.app.state.cluster_pairing
    code = secrets.token_hex(4)
    await store.manual_authorize(f"http://{name}.ts.net:6970", code)
    got = await store.manual_claim(name, code)
    assert got is not None
    return got[0]


def node_did(key: bytes, name: str = "taosdesktop") -> str:
    from tinyagentos.routes.cluster_sso_node import node_did_for

    return node_did_for(name, key)


async def link(hub, key: bytes, user_id: str, *, uid: int = UID, name: str = "taosdesktop",
               opted_in: bool = True) -> str:
    """What the owner's one approval leaves behind: the link and the opt-in."""
    did = node_did(key, name)
    await hub.app.state.sso.set_node_link(node_did=did, local_uid=uid, user_id=user_id)
    if opted_in:
        await hub.app.state.sso.approve_device(user_id=user_id, node_did=did)
    return did


def bare_client(hub) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=hub.asgi), base_url="http://pi")


def session_client(hub, token: str) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=hub.asgi), base_url="http://pi",
                       cookies={"taos_session": token}, event_hooks=csrf_event_hooks())


def second_person(hub, username: str = "bob") -> tuple[str, str]:
    """``(user_id, session)`` of another person on this hub."""
    from helpers.two_nodes import node_env

    auth = hub.app.state.auth
    with node_env(hub.data_dir):
        code = auth.add_user_invite(username, "admin")
        auth.complete_invite(username, code, username.title(), "", f"{username}pass123")
        user_id = auth.find_user(username)["id"]
        return user_id, auth.create_session(user_id=user_id, long_lived=True)


def signed(key: bytes, path: str, body: dict, name: str = "taosdesktop") -> tuple[bytes, dict]:
    raw = json.dumps(body).encode()
    headers = sign_request_headers(key, name, "POST", path, raw)
    headers["Content-Type"] = "application/json"
    return raw, headers


async def ask_key(hub, key: bytes, *, uid: int = UID, name: str = "taosdesktop", nonce: str | None = None):
    raw, headers = signed(key, NODE_SAVER, {
        "local_uid": uid, "local_user": f"user{uid}", "kind": "saver",
        "nonce": nonce or secrets.token_hex(16)}, name)
    async with bare_client(hub) as c:
        return await c.post(NODE_SAVER, content=raw, headers=headers)


__all__ = ["NODE_SAVER", "SETTINGS", "UID", "admin_client", "ask_key", "bare_client", "close_hub",
           "link", "make_hub", "node_did", "pair", "second_person", "session_client", "signed"]
