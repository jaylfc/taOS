"""The link's life with the controller, and agents made by older installs."""
from __future__ import annotations

import asyncio
import socket
import sys

import pytest

from agent_link_fakes import InstanceList
from tinyagentos import containers
from tinyagentos.agent_link import link as link_mod

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="SO_BINDTODEVICE is Linux")

PROFILE = "devices:\n  eth0: {type: nic, network: lo}\n"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _accepts(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.mark.asyncio
async def test_the_controller_lifespan_starts_and_stops_the_link(app, monkeypatch):
    others = InstanceList()

    async def run(cmd, timeout=120):
        if cmd[:3] == ["incus", "profile", "show"]:
            return 0, PROFILE
        return await others(cmd, timeout)

    monkeypatch.setattr(containers, "_run", run)
    app.state.llm_gateway_agent_port = llm = _free_port()
    app.state.agent_controller_port = ctl = _free_port()
    async with app.router.lifespan_context(app):
        for _ in range(100):
            if _accepts(llm) and _accepts(ctl):
                break
            await asyncio.sleep(0.05)
        assert _accepts(llm) and _accepts(ctl)
        assert link_mod.current().listeners.cards == ["lo"]
    assert link_mod.current() is None
    assert not _accepts(llm) and not _accepts(ctl)
