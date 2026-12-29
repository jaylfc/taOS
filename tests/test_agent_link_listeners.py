"""The tied sockets on the agents' bridge: lookup, tying and the watcher."""
from __future__ import annotations

import asyncio
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from tinyagentos import containers
from tinyagentos.agent_link import bridge, sockets, watcher

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="SO_BINDTODEVICE is Linux")

PROFILE = """config: {}
devices:
  eth0:
    name: eth0
    network: br-agents
    type: nic
  root:
    path: /
    pool: default
    type: disk
name: default
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _accepts(address: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex((address, port)) == 0


async def _app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def _fake_profile(monkeypatch, text, code=0):
    seen = []

    async def run(cmd, timeout=120):
        seen.append(cmd)
        return code, text

    monkeypatch.setattr(containers, "_run", run)
    return seen


@pytest.mark.asyncio
async def test_bridge_is_read_from_the_default_profile(monkeypatch):
    seen = _fake_profile(monkeypatch, PROFILE)
    assert await bridge.default_bridges() == ["br-agents"]
    assert seen == [["incus", "profile", "show", "default"]]


@pytest.mark.asyncio
async def test_bridge_of_an_unmanaged_parent_nic(monkeypatch):
    _fake_profile(monkeypatch, PROFILE.replace("network: br-agents", "nictype: bridged\n    parent: br0"))
    assert await bridge.default_bridges() == ["br0"]


@pytest.mark.asyncio
@pytest.mark.parametrize("text,code", [("devices: {}\n", 0), ("Error: not running", 1), (":\n- [", 0)])
async def test_bridge_is_never_guessed(monkeypatch, text, code):
    _fake_profile(monkeypatch, text, code)
    assert await bridge.default_bridges() == []


def test_card_address_comes_from_the_kernel():
    assert bridge.card_address("lo") == ("127.0.0.1", socket.if_nametoindex("lo"))
    assert bridge.card_address("nosuchcard0") is None


def test_socket_is_tied_before_it_is_bound(monkeypatch):
    calls = []

    class Recording(socket.socket):
        def setsockopt(self, level, name, value):
            if name == socket.SO_BINDTODEVICE:
                calls.append("tie")
            super().setsockopt(level, name, value)

        def bind(self, address):
            calls.append(f"bind {address[0]}")
            super().bind(address)

        def listen(self, backlog=0):
            calls.append("listen")
            super().listen(backlog)

    monkeypatch.setattr(socket, "socket", Recording)
    sock = sockets.open_tied_socket("lo", "127.0.0.1", 0)
    try:
        assert calls == ["tie", "bind 127.0.0.1", "listen"]
        assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, 16).rstrip(b"\0") == b"lo"
        assert sock.getsockname()[0] == "127.0.0.1"
    finally:
        sock.close()


def test_nothing_listens_when_tying_fails():
    port = _free_port()
    with pytest.raises(sockets.TieError) as failure:
        sockets.open_tied_socket("nosuchcard0", "127.0.0.1", port)
    assert "nosuchcard0" in str(failure.value)
    assert not _accepts("127.0.0.1", port)


def test_the_wildcard_address_is_refused():
    with pytest.raises(sockets.TieError):
        sockets.open_tied_socket("lo", "0.0.0.0", _free_port())


def _listeners(port, table):
    link = watcher.LinkListeners(lambda card: {port: _app}, read_address=table.get)
    link.set_cards(["lo"])
    return link


async def _get(address, port):
    async with httpx.AsyncClient(timeout=3) as client:
        return (await client.get(f"http://{address}:{port}/")).text


@pytest.mark.asyncio
async def test_bridge_missing_at_start_then_appears():
    port, table = _free_port(), {"lo": None}
    link = _listeners(port, table)
    try:
        assert await link.tick() == set()
        assert link.address("lo") is None
        assert "lo" in link.failures
        table["lo"] = ("127.0.0.2", 1)
        assert await link.tick() == {"lo"}
        assert await _get("127.0.0.2", port) == "ok"
        assert link.failures == {}
        assert await link.tick() == set()
    finally:
        await link.close()
    assert not _accepts("127.0.0.2", port)


@pytest.mark.asyncio
async def test_new_address_moves_the_socket():
    port, table = _free_port(), {"lo": ("127.0.0.2", 1)}
    link = _listeners(port, table)
    try:
        await link.tick()
        table["lo"] = ("127.0.0.3", 1)
        assert await link.tick() == {"lo"}
        assert await _get("127.0.0.3", port) == "ok"
        assert not _accepts("127.0.0.2", port)
    finally:
        await link.close()


@pytest.mark.asyncio
async def test_bridge_made_again_with_the_same_address_gets_a_new_socket():
    port, table = _free_port(), {"lo": ("127.0.0.2", 1)}
    link = _listeners(port, table)
    try:
        await link.tick()
        first = link.sockets("lo")
        table["lo"] = ("127.0.0.2", 2)
        assert await link.tick() == {"lo"}
        assert link.sockets("lo") and link.sockets("lo") != first
        assert all(s.fileno() == -1 for s in first)
        assert await _get("127.0.0.2", port) == "ok"
    finally:
        await link.close()


@pytest.mark.asyncio
async def test_watcher_loop_picks_up_a_change_without_asking_incus(monkeypatch):
    seen = _fake_profile(monkeypatch, PROFILE)
    port, table, bound = _free_port(), {"lo": None}, []
    link = watcher.LinkListeners(lambda card: {port: _app}, read_address=table.get, interval=0.05)
    link.set_cards(["lo"])

    async def on_bound(cards):
        bound.append(cards)

    task = asyncio.create_task(link.run(on_bound))
    try:
        await asyncio.sleep(0.1)
        table["lo"] = ("127.0.0.2", 1)
        for _ in range(60):
            if bound:
                break
            await asyncio.sleep(0.05)
        assert bound == [{"lo"}]
        assert seen == []
    finally:
        task.cancel()
        await link.close()


@pytest.mark.asyncio
async def test_link_servers_use_the_same_backlog_as_the_other_listeners():
    link = _listeners(_free_port(), {"lo": ("127.0.0.2", 1)})
    try:
        await link.tick()
        assert [s.config.backlog for s, _ in link._bound["lo"]._servers] == [128]
    finally:
        await link.close()


@pytest.mark.asyncio
async def test_link_servers_leave_the_signal_handlers_alone():
    import signal

    before = signal.getsignal(signal.SIGTERM)
    port, table = _free_port(), {"lo": ("127.0.0.2", 1)}
    link = _listeners(port, table)
    await link.tick()
    await asyncio.sleep(0.2)
    assert signal.getsignal(signal.SIGTERM) == before
    table["lo"] = ("127.0.0.3", 1)
    await link.tick()
    await link.close()
    assert signal.getsignal(signal.SIGTERM) == before


def test_real_card_in_a_private_network_namespace():
    """A dummy card: missing, added, readdressed, deleted and added again."""
    probe = subprocess.run(["unshare", "-Urn", "ip", "link", "add", "d0", "type", "dummy"],
                           capture_output=True)
    if probe.returncode != 0:
        pytest.skip("unprivileged network namespaces are not available here")
    script = Path(__file__).with_name("agent_link_netns_check.py")
    root = Path(bridge.__file__).resolve().parents[2]
    done = subprocess.run(["unshare", "-Urn", sys.executable, str(script), str(root)],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
