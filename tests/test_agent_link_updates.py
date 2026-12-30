"""Linked agents after a restart or a new bridge address; older agents untouched."""
from __future__ import annotations

import copy
import socket
import sys

import pytest
import pytest_asyncio

from agent_link_container import FakeContainerHost
from tinyagentos import agent_controller_listener, containers
from tinyagentos.agent_link import forwarder
from tinyagentos.agent_link import link as link_mod
from tinyagentos.agent_link.updates import is_linked
from tinyagentos.llm_gateway import cutover

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="SO_BINDTODEVICE is Linux")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest_asyncio.fixture
async def rig(client, app, monkeypatch):
    app.state.llm_gateway_listener_identity = "llm-nonce"
    app.state.agent_controller_listener_identity = "ctl-nonce"
    app.state.config.agents = [{"name": "new", "link": "network"}]
    host = FakeContainerHost()
    host.exists = True
    monkeypatch.setattr(containers, "_run", host)
    monkeypatch.setattr(forwarder, "CHECK_ATTEMPTS", 2)
    monkeypatch.setattr(forwarder, "CHECK_DELAY", 0.05)
    link = link_mod.AgentLink(app, llm_port=_free_port(), ctl_port=_free_port())
    table = {"lo": ("127.0.0.1", 1)}
    link.listeners._read = table.get
    monkeypatch.setattr(link_mod, "_current", link)
    host.link, host.table, host.app = link, table, app
    await link.refresh()
    await link.settled()
    host.calls.clear()
    yield host
    await link.stop()


def _env(host, address):
    return forwarder.env_text(host.link.env_for(address, 6969))


@pytest.mark.asyncio
async def test_an_old_target_is_rewritten_and_the_lease_renewed(rig):
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    await rig.link.update_agents()
    assert rig.files["/etc/taos/link.env"] == _env(rig, "127.0.0.1")
    assert "networkctl reconfigure eth0" in rig.files["retarget"]
    assert len(rig.of("taos-link-check")) == 2


@pytest.mark.asyncio
async def test_the_address_filter_is_applied_again_before_the_lease_is_renewed(rig):
    """Incus pins the old address on a running nic; a new lease is dropped."""
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    await rig.link.update_agents()
    words = [" ".join(c) for c in rig.calls]
    off = next(i for i, w in enumerate(words) if "security.ipv4_filtering=false" in w)
    on = next(i for i, w in enumerate(words) if "security.ipv4_filtering=true" in w)
    renewed = next(i for i, w in enumerate(words) if "taos-link-retarget" in w)
    assert off < on < renewed


@pytest.mark.asyncio
async def test_a_nic_without_the_filter_is_not_given_one(rig):
    rig.ipv4_filtering = ""
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    await rig.link.update_agents()
    assert rig.of("config", "set") == []


@pytest.mark.asyncio
async def test_a_refused_filter_is_logged_and_the_update_goes_on(rig, caplog):
    rig.filter_set_refused = True
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    await rig.link.update_agents()
    assert "address filter" in caplog.text
    assert rig.files["/etc/taos/link.env"] == _env(rig, "127.0.0.1")


@pytest.mark.asyncio
async def test_a_right_target_is_only_checked(rig):
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.1")
    await rig.link.update_agents()
    assert rig.of("taos-link-retarget") == [] and rig.of("taos-link-install") == []


@pytest.mark.asyncio
async def test_a_new_bridge_address_reaches_the_running_agent(rig):
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.1")
    rig.table["lo"] = ("127.0.0.2", 1)
    await rig.link.refresh()
    await rig.link.settled()
    assert rig.files["/etc/taos/link.env"] == _env(rig, "127.0.0.2")


@pytest.mark.asyncio
async def test_a_stopped_agent_gets_the_target_when_it_starts(rig):
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    rig.status = "Stopped"
    await rig.link.update_agents()
    assert rig.of("exec") == []
    rig.status = "Running"
    assert (await containers.start_container("taos-agent-new"))["success"]
    await rig.link.settled()
    assert rig.files["/etc/taos/link.env"] == _env(rig, "127.0.0.1")


@pytest.mark.asyncio
async def test_an_agent_that_is_still_booting_is_tried_again(rig, monkeypatch):
    monkeypatch.setattr(link_mod, "RETRY_DELAY_SECS", 0.05)
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    rig.booting = 3
    assert (await containers.start_container("taos-agent-new"))["success"]
    await rig.link.settled()
    assert rig.files["/etc/taos/link.env"] == _env(rig, "127.0.0.1")


@pytest.mark.asyncio
async def test_an_agent_that_never_comes_up_is_given_up_on(rig, monkeypatch, caplog):
    monkeypatch.setattr(link_mod, "RETRY_DELAY_SECS", 0.01)
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    rig.booting = 1000
    await rig.link.update_agents()
    assert len(rig.of("taos-link-retarget")) == link_mod.UPDATE_ATTEMPTS
    assert "not reaching taOS" in caplog.text


@pytest.mark.asyncio
async def test_an_answered_check_that_fails_is_not_repeated(rig, monkeypatch):
    """Each round toggles the filter and restarts the forwarders: only a
    container that could not be worked on is tried again."""
    monkeypatch.setattr(link_mod, "RETRY_DELAY_SECS", 0.01)
    rig.files["/etc/taos/link.env"] = _env(rig, "127.0.0.9")
    rig.blocked = True
    await rig.link.update_agents()
    assert len(rig.of("taos-link-retarget")) == 1


@pytest.mark.asyncio
async def test_not_knowing_whether_it_runs_is_said_not_skipped(rig, monkeypatch, caplog):
    monkeypatch.setattr(link_mod, "RETRY_DELAY_SECS", 0.01)
    rig.exists = False
    await rig.link.update_agents()
    assert "could not say whether it is running" in caplog.text


@pytest.mark.asyncio
async def test_saved_state_of_an_older_install_is_left_untouched(rig):
    old = [{"name": "new", "host": "10.0.0.5", "llm_key": "sk-x"},
           {"name": "far", "remote": "worker", "link": "network"},
           {"name": "native", "framework": "smolagents"}]
    assert [a["name"] for a in old if is_linked(a)] == []
    rig.app.state.config.agents = copy.deepcopy(old)
    await rig.link.update_agents()
    await containers.start_container("taos-agent-new")
    await rig.link.settled()
    assert rig.app.state.config.agents == old
    assert rig.of("exec") == [] and rig.of("device") == []


@pytest.mark.asyncio
async def test_startup_reconciles_leave_a_linked_agent_alone(rig, tmp_data_dir):
    agents = rig.app.state.config.agents
    gateway = await cutover.reconcile_agents(
        agents=agents, data_dir=tmp_data_dir, gateway_port=7838, listener_ready=True)
    controller = await agent_controller_listener.reconcile_agents(
        agents=agents, main_port=6969, agent_port=6972, listener_ready=True)
    for report in (gateway, controller):
        assert report["skipped"] == [] and report["repointed"] == []
        assert report["unchanged"] == [{"agent": "new", "connect": "network"}]
    assert rig.of("device") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("port", ["bad", "0", "65536", "-1"])
async def test_an_invalid_saved_port_is_reported_and_left_alone(rig, port, caplog):
    rig.files["/etc/taos/link.env"] = kept = (
        f"TAOS_LINK_LLM=127.0.0.9:1\nTAOS_LINK_CTL=127.0.0.9:2\nTAOS_LINK_LLM_LISTEN=4000\nTAOS_LINK_CTL_LISTEN={port}\n")
    await rig.link.update_agents()
    assert "not a port number" in caplog.text
    assert rig.files["/etc/taos/link.env"] == kept


@pytest.mark.asyncio
async def test_one_agent_that_fails_does_not_stop_the_others(rig, monkeypatch):
    rig.app.state.config.agents = [{"name": n, "link": "network"} for n in ("odd", "fine")]
    seen = []

    async def update(link, container):
        seen.append(container)
        if container == "taos-agent-odd":
            raise ValueError("something nobody thought of")

    monkeypatch.setattr(link_mod, "update_container", update)
    await rig.link.update_agents()
    assert seen == ["taos-agent-odd", "taos-agent-fine"]
