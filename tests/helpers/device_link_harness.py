"""Shared three-controller harness for the device-link tests.

Builds real in-process apps with private data dirs, real session auth and
CSRF, and an ASGI mesh transport so routes, middleware, signatures, the outbox
and state sync run end to end. Peer hosts use the ``.ts.net`` suffix because
plaintext http is only accepted for tailnet hosts.
"""
from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

import httpx
from helpers.two_nodes import close_node, make_node, node_env
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks


def host_of(node) -> str:
    return f"{node.name}.ts.net"


def url_of(node) -> str:
    return f"http://{host_of(node)}"


class MeshTransport(httpx.AsyncBaseTransport):
    """Route http://node-x.ts.net to the real ASGI apps."""

    def __init__(self, nodes: dict[str, Any]) -> None:
        self._transports = {host_of(n): ASGITransport(app=n.asgi) for n in nodes.values()}
        self.offline: set[str] = set()
        self.seen: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host or ""
        self.seen.append(request)
        if host in self.offline:
            raise httpx.ConnectError(f"simulated offline peer: {host}")
        transport = self._transports.get(host)
        if transport is None:
            raise httpx.ConnectError(f"unknown peer host: {host}")
        return await transport.handle_async_request(request)


async def init_node_full(name: str, data_dir: Path):
    node = await make_node(name, data_dir)
    for attr in ("notifications", "device_link", "auth_requests", "agent_scope_requests", "decision_store"):
        store = getattr(node.app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is None:
            await store.init()
    auth = node.app.state.auth
    with node_env(node.data_dir):
        auth.setup_user("admin", "Owner", "", "testpass")
        rec = auth.find_user("admin")
        assert rec is not None
        node.owner_user_id = rec["id"]
        node.session_cookie = auth.create_session(user_id=rec["id"], long_lived=True)
    return node


def admin_client(node) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=node.asgi),
        base_url=f"http://{node.name}",
        cookies={"taos_session": node.session_cookie},
        event_hooks=csrf_event_hooks(),
    )


def bearer_client(node, token: str) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=node.asgi),
        base_url=f"http://{node.name}",
        headers={"Authorization": f"Bearer {token}"},
    )


async def agent_token(node, name: str = "gate-agent") -> str:
    """A per-agent local token bound to a registry agent owned by the node owner."""
    registry = node.app.state.agent_registry
    if getattr(registry, "_db", None) is None:
        await registry.init()
    rec =await registry.register(framework="none", display_name=name, user_id=node.owner_user_id)
    node.app.state.config.agents.append(
        {"name": name, "host": "", "qmd_index": name, "registry_canonical_id": rec["canonical_id"]}
    )
    return node.app.state.auth.mint_agent_local_token(name, rec["canonical_id"])


async def close_node_full(node) -> None:
    for attr in ("device_link", "notifications", "auth_requests", "agent_scope_requests", "decision_store"):
        store = getattr(node.app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is not None:
            await store.close()
    await close_node(node)


async def make_mesh(tmp_path: Path, names=("node-a", "node-b", "node-c")):
    nodes = [await init_node_full(n, tmp_path / n[-1]) for n in names]
    mesh = MeshTransport({n.name: n for n in nodes})
    http_client = httpx.AsyncClient(transport=mesh)
    for n in nodes:
        dl = getattr(n.app.state, "device_link", None)
        if dl is not None:
            dl.set_http_client(http_client)
    return nodes, mesh, http_client


async def close_mesh(nodes, http_client) -> None:
    await http_client.aclose()
    for n in nodes:
        await close_node_full(n)


async def link(origin, peer, *, send: bool = True, receive: bool = True, answer: bool = False):
    """Pair *origin* and *peer* through a link bundle redeemed once.

    Returns ``(origin_did, peer_did)``. The toggles are set on both ends.
    """
    async with admin_client(origin) as ca, admin_client(peer) as cb:
        ida = (await ca.get("/api/settings/device-link/identity")).json()
        idb = (await cb.get("/api/settings/device-link/identity")).json()
        rb = await ca.post("/api/settings/device-link/bundles", json={"base_url": url_of(origin)})
        if rb.status_code in (404, 405):  # RED-PHASE-ONLY legacy fallback
            ab, ba = f"dl-tok-{secrets.token_hex(16)}", f"dl-tok-{secrets.token_hex(16)}"
            for c, own, other, i_tok, o_tok in ((ca, origin, peer, ba, ab), (cb, peer, origin, ab, ba)):
                oid = idb if other is peer else ida
                r = await c.post("/api/settings/device-link/peers", json={
                    "peer_did": oid["device_id"], "name": other.name, "base_url": url_of(other),
                    "pubkey_pem": oid["pubkey_pem"], "inbound_token": i_tok, "outbound_token": o_tok,
                    "local_user_id": own.owner_user_id})
                assert r.status_code == 201, r.text
        else:
            assert rb.status_code == 200, rb.text
            rr = await cb.post(
                "/api/settings/device-link/peers",
                json={"bundle": rb.json()["bundle"], "my_base_url": url_of(peer), "name": origin.name},
            )
            assert rr.status_code == 201, rr.text
        patch: dict[str, Any] = {"send_enabled": send, "receive_enabled": receive}
        if answer:
            patch["answer_enabled"] = True
        for client, did in ((ca, idb["device_id"]), (cb, ida["device_id"])):
            t = await client.patch(f"/api/settings/device-link/peers/{did}", json=patch)
            assert t.status_code == 200, t.text
    return ida["device_id"], idb["device_id"]
