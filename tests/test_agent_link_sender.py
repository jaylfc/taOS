"""Who may talk on the tied sockets: the address says which agent, and the
credential has to be that agent's."""
from __future__ import annotations

import asyncio
import socket
import sys

import httpx
import pytest
import pytest_asyncio

from agent_link_fakes import InstanceList, instance
from tinyagentos import containers
from tinyagentos.agent_link import directory as directory_mod
from tinyagentos.agent_link import link as link_mod
from tinyagentos.agent_link import watcher
from tinyagentos.litellm_keystore import LiteLLMKeyStore, default_keystore_path

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="SO_BINDTODEVICE is Linux")

BRIDGE = "127.0.0.2"
OURS, OTHER_AGENT, STORE_APP = "127.0.0.11", "127.0.0.12", "127.0.0.13"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Rig:
    def __init__(self, app, incus, clock, link, directory, ports, data_dir):
        self.app, self.incus, self.clock, self.link = app, incus, clock, link
        self.directory, self.llm, self.ctl, self.data_dir = directory, *ports, data_dir

    async def get(self, port, path, *, source=OURS, headers=None):
        transport = httpx.AsyncHTTPTransport(local_address=source)
        async with httpx.AsyncClient(transport=transport, timeout=10) as http:
            return await http.get(f"http://{BRIDGE}:{port}{path}", headers=headers or {})

    def key(self, agent):
        return LiteLLMKeyStore(default_keystore_path(self.data_dir)).mint(agent, ["default"])

    def token(self, agent):
        return self.app.state.auth.mint_agent_local_token(agent)


@pytest_asyncio.fixture
async def rig(client, app, tmp_data_dir, monkeypatch):
    app.state.config.agents = [{"name": "one"}, {"name": "two"},
                               {"name": "far", "remote": "worker"}]
    app.state.llm_gateway_listener_identity = "llm-nonce"
    app.state.agent_controller_listener_identity = "ctl-nonce"
    incus = InstanceList(instance("taos-agent-one", OURS),
                         instance("taos-agent-two", OTHER_AGENT),
                         instance("taos-app-store", STORE_APP))
    monkeypatch.setattr(containers, "_run", incus)
    clock = Clock()
    agents = directory_mod.AgentDirectory(lambda: app.state.config.agents, clock=clock)
    ports = (_free_port(), _free_port())
    link = watcher.LinkListeners(
        lambda card: link_mod.link_apps(app, card, agents, llm_port=ports[0], ctl_port=ports[1]),
        read_address={"lo": (BRIDGE, 1)}.get)
    link.set_cards(["lo"])
    await link.tick()
    yield Rig(app, incus, clock, link, agents, ports, tmp_data_dir)
    await link.close()


@pytest.mark.asyncio
async def test_our_agent_is_answered_and_stamped(rig):
    ctl = await rig.get(rig.ctl, "/api/health")
    assert ctl.status_code == 200
    assert ctl.headers["x-taos-agent-listener"] == "ctl-nonce"
    llm = await rig.get(rig.llm, "/api/health")
    assert llm.status_code == 404
    assert llm.headers["x-taos-llm-listener"] == "llm-nonce"


@pytest.mark.asyncio
async def test_the_app_behind_still_sees_the_constant_agent_address(rig):
    seen = []

    inner = rig.app.__call__

    async def record(scope, receive, send):
        seen.append(scope["client"])
        await inner(scope, receive, send)

    apps = link_mod.link_apps(record, "lo", rig.directory, llm_port=1, ctl_port=2)
    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {"type": "http", "method": "GET", "path": "/api/health", "raw_path": b"/api/health",
             "query_string": b"", "headers": [], "client": (OURS, 5), "server": (BRIDGE, 2),
             "scheme": "http", "http_version": "1.1", "root_path": ""}
    await apps[2](scope, receive, send)
    assert seen == [("192.0.2.1", 0)]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", [STORE_APP, "127.0.0.99"])
async def test_anything_that_is_not_our_agent_gets_403(rig, source):
    for port in (rig.llm, rig.ctl):
        reply = await rig.get(port, "/api/health", source=source)
        assert reply.status_code == 403
        assert reply.headers["connection"] == "close"
        assert "x-taos-agent-listener" not in reply.headers
        assert "x-taos-llm-listener" not in reply.headers


@pytest.mark.asyncio
async def test_forwarded_headers_cannot_borrow_an_agents_address(rig):
    reply = await rig.get(rig.ctl, "/api/health", source=STORE_APP,
                          headers={"X-Forwarded-For": OURS})
    assert reply.status_code == 403


@pytest.mark.asyncio
async def test_remote_stopped_and_twice_claimed_addresses_are_refused(rig):
    rig.incus.instances = [
        instance("taos-agent-far", "127.0.0.21"),
        instance("taos-agent-one", "127.0.0.22", status="Stopped"),
        instance("taos-agent-one", "127.0.0.23"),
        instance("taos-app-store", "127.0.0.23"),
        instance("taos-agent-two", "127.0.0.24", card="another0"),
    ]
    for source in ("127.0.0.21", "127.0.0.22", "127.0.0.23", "127.0.0.24"):
        rig.clock.now += 3
        assert (await rig.get(rig.ctl, "/api/health", source=source)).status_code == 403


@pytest.mark.asyncio
async def test_unknown_address_reads_the_list_once_per_two_seconds(rig):
    await rig.get(rig.ctl, "/api/health")
    assert rig.incus.reads == 1
    rig.clock.now += 3
    for _ in range(3):
        await rig.get(rig.ctl, "/api/health", source="127.0.0.99")
    assert rig.incus.reads == 2
    await rig.get(rig.ctl, "/api/health")
    assert rig.incus.reads == 2, "a known address costs no read"


@pytest.mark.asyncio
async def test_simultaneous_unknown_callers_share_one_read(rig):
    await asyncio.gather(*[rig.get(rig.ctl, "/api/health") for _ in range(5)])
    assert rig.incus.reads == 1


@pytest.mark.asyncio
async def test_unreadable_list_keeps_known_addresses_and_refuses_the_rest(rig):
    rig.incus.readable = False
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 403
    rig.incus.readable = True
    rig.clock.now += 3
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 200
    rig.incus.readable = False
    rig.clock.now += 60
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 200
    assert (await rig.get(rig.ctl, "/api/health", source=OTHER_AGENT)).status_code == 200
    assert (await rig.get(rig.ctl, "/api/health", source="127.0.0.99")).status_code == 403
    rig.clock.now += 600
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 403
    rig.incus.readable = True
    rig.clock.now += 3
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("own_id", ["id-one", None])
async def test_another_agents_registry_token_is_refused(rig, own_id):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from tinyagentos.agent_registry_store import mint_registry_token

    pem = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    rig.app.state.config.agents = [{"name": "one", "registry_canonical_id": own_id},
                                   {"name": "two", "registry_canonical_id": "id-two"}]

    async def ask(who):
        token = mint_registry_token(who, pem)
        reply = await rig.get(rig.ctl, "/api/health", headers={"Authorization": f"Bearer {token}"})
        return reply.status_code

    assert await ask("id-two") == 403
    assert await ask("id-one") == 200
    assert await ask("id-of-nobody-here") == (403 if own_id else 200)


@pytest.mark.asyncio
async def test_a_slow_credential_check_does_not_hold_up_the_others(rig):
    import threading

    from tinyagentos.agent_link.sender import create_sender_app

    loop_thread, seen = threading.get_ident(), []

    async def inner(scope, receive, send):
        pass

    app = create_sender_app(inner, card="lo", directory=rig.directory,
                            refuse=lambda headers, agent: seen.append(threading.get_ident()))
    await app({"type": "http", "client": (OURS, 5), "headers": []}, None, None)
    assert seen and seen[0] != loop_thread


@pytest.mark.asyncio
async def test_a_reused_address_is_not_remembered_for_ever(rig):
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 200
    rig.incus.instances = [instance("taos-app-store", OURS)]
    rig.clock.now += 11
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 403


@pytest.mark.asyncio
async def test_a_deploying_container_is_ours_only_while_it_deploys(rig):
    rig.incus.instances = [instance("taos-agent-new", OURS)]
    with rig.directory.deploying("taos-agent-new", "new"):
        assert (await rig.get(rig.ctl, "/api/health")).status_code == 200
    assert (await rig.get(rig.ctl, "/api/health")).status_code == 403


@pytest.mark.asyncio
async def test_the_machines_own_token_is_refused_on_the_model_port(rig):
    host = rig.app.state.auth.get_local_token()
    reply = await rig.get(rig.llm, "/v1/models", headers={"Authorization": f"Bearer {host}"})
    assert reply.status_code == 403


@pytest.mark.asyncio
async def test_the_machines_own_token_is_refused_on_the_controller_port(rig):
    """No agent is given it: the deployer mints each one a token of its own."""
    host = {"Authorization": f"Bearer {rig.app.state.auth.get_local_token()}"}
    reply = await rig.get(rig.ctl, "/api/health", headers=host)
    assert reply.status_code == 403
    mine = {"Authorization": f"Bearer {rig.token('one')}"}
    assert (await rig.get(rig.ctl, "/api/health", headers=mine)).status_code == 200


@pytest.mark.asyncio
async def test_a_model_key_must_belong_to_the_agent_at_that_address(rig):
    mine = {"Authorization": f"Bearer {rig.key('one')}"}
    theirs = {"Authorization": f"Bearer {rig.key('two')}"}
    assert (await rig.get(rig.llm, "/v1/models", headers=mine)).status_code == 200
    assert (await rig.get(rig.llm, "/v1/models", headers=theirs)).status_code == 403
    assert (await rig.get(rig.llm, "/v1/models", source=OTHER_AGENT, headers=theirs)).status_code == 200
    stranger = {"Authorization": "Bearer sk-not-a-key-of-anyone"}
    assert (await rig.get(rig.llm, "/v1/models", headers=stranger)).status_code == 403
    assert (await rig.get(rig.llm, "/v1/models")).status_code == 401


@pytest.mark.asyncio
async def test_an_agent_token_must_belong_to_the_agent_at_that_address(rig):
    mine, theirs = rig.token("one"), rig.token("two")
    ok = await rig.get(rig.ctl, "/api/health", headers={"Authorization": f"Bearer {mine}"})
    assert ok.status_code == 200
    bad = await rig.get(rig.ctl, "/api/health", headers={"Authorization": f"bearer  {theirs}"})
    assert bad.status_code == 403
    key = await rig.get(rig.ctl, "/api/llm/v1/models",
                        headers={"Authorization": f"Bearer {rig.key('two')}"})
    assert key.status_code == 403


@pytest.mark.asyncio
async def test_403_is_answered_before_a_body_is_read(rig):
    reader, writer = await asyncio.open_connection(BRIDGE, rig.llm, local_addr=(STORE_APP, 0))
    writer.write(b"POST /v1/chat/completions HTTP/1.1\r\nHost: a\r\nContent-Length: 1000000\r\n\r\n")
    await writer.drain()
    head = await asyncio.wait_for(reader.read(), timeout=5)
    writer.close()
    assert head.startswith(b"HTTP/1.1 403")


@pytest.mark.asyncio
async def test_a_websocket_from_elsewhere_is_closed_before_the_app_sees_it(rig):
    reached, sent = [], []

    async def accepting(scope, receive, send):
        reached.append(scope["client"])
        await send({"type": "websocket.accept"})

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "websocket.connect"}

    apps = link_mod.link_apps(accepting, "lo", rig.directory, llm_port=1, ctl_port=2)
    for app_ in apps.values():
        sent.clear()
        scope = {"type": "websocket", "path": "/ws/chat", "headers": [], "client": (STORE_APP, 5)}
        await app_(scope, receive, send)
        assert sent == [{"type": "websocket.close", "code": 1008}]
    assert reached == []
    await apps[2]({"type": "websocket", "path": "/ws/chat", "headers": [], "client": (OURS, 5)},
                  receive, send)
    assert reached == [("192.0.2.1", 0)]


@pytest.mark.asyncio
async def test_lifespan_hook_does_nothing_unless_main_recorded_the_ports(app, monkeypatch):
    seen = InstanceList()
    monkeypatch.setattr(containers, "_run", seen)
    link_mod.start_agent_link(app)
    assert link_mod.current() is None
    await link_mod.stop_agent_link()
    assert seen.calls == []


@pytest.mark.asyncio
async def test_lifespan_hook_retries_the_bridge_lookup_until_incus_answers(app, monkeypatch):
    answers = [(1, "Error: not running"), (0, "devices:\n  eth0: {type: nic, network: lo}\n")]

    async def run(cmd, timeout=120):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    monkeypatch.setattr(containers, "_run", run)
    monkeypatch.setattr(link_mod, "LOOKUP_DELAYS", (0.05,))
    app.state.llm_gateway_agent_port = _free_port()
    app.state.agent_controller_port = _free_port()
    link_mod.start_agent_link(app)
    try:
        for _ in range(100):
            if link_mod.current().listeners.address("lo"):
                break
            await asyncio.sleep(0.05)
        assert link_mod.current().listeners.address("lo") == "127.0.0.1"
    finally:
        await link_mod.stop_agent_link()
    assert link_mod.current() is None
