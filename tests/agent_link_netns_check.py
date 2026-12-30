"""Run by test_agent_link_listeners inside ``unshare -Urn`` (own network)."""
import asyncio
import socket
import subprocess
import sys

sys.path.insert(0, sys.argv[1])

from tinyagentos.agent_link import watcher  # noqa: E402

PORT = 7838


def ip(*args):
    subprocess.run(["ip", *args], check=True)


def card(address):
    ip("link", "add", "d0", "type", "dummy")
    ip("addr", "add", f"{address}/24", "dev", "d0")
    ip("link", "set", "d0", "up")


def accepts(address):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex((address, PORT)) == 0


async def app(scope, receive, send):
    return None


async def main():
    ip("link", "set", "lo", "up")
    link = watcher.LinkListeners(lambda name: {PORT: app})
    link.set_cards(["d0"])
    assert await link.tick() == set(), "no card yet"
    card("10.9.0.1")
    assert await link.tick() == {"d0"}
    assert accepts("10.9.0.1")
    ip("addr", "flush", "dev", "d0")
    ip("addr", "add", "10.9.1.1/24", "dev", "d0")
    assert await link.tick() == {"d0"}
    assert accepts("10.9.1.1")
    ip("link", "del", "d0")
    assert await link.tick() == set()
    card("10.9.1.1")
    assert await link.tick() == {"d0"}, "same address, new interface number"
    assert accepts("10.9.1.1")
    await link.close()
    assert not accepts("10.9.1.1")


asyncio.run(main())
