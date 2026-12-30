"""Creating an agent over the bridge: no proxy device, no project change."""
from __future__ import annotations

import asyncio
import socket
import sys

import pytest
import pytest_asyncio

from agent_link_container import FakeContainerHost
from tinyagentos import containers
from tinyagentos.agent_link import connect, forwarder
from tinyagentos.agent_link import link as link_mod
from tinyagentos.deployer import DeployRequest, deploy_agent

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="SO_BINDTODEVICE is Linux")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest_asyncio.fixture
async def rig(client, app, monkeypatch):
    app.state.llm_gateway_listener_identity = "llm-nonce"
    app.state.agent_controller_listener_identity = "ctl-nonce"
    host = FakeContainerHost()
    monkeypatch.setattr(containers, "_run", host)
    monkeypatch.setattr(forwarder, "CHECK_ATTEMPTS", 2)
    monkeypatch.setattr(forwarder, "CHECK_DELAY", 0.05)
    link = link_mod.AgentLink(app, llm_port=_free_port(), ctl_port=_free_port())
    monkeypatch.setattr(link_mod, "_current", link)
    host.link = link
    yield host
    await link.listeners.close()


def _request(tmp_path, **extra):
    return DeployRequest(name="new", framework="none", model=None, data_dir=tmp_path,
                         extra_config={"agent_controller_port": 6972}, **extra)


@pytest.mark.asyncio
async def test_a_new_agent_is_linked_over_the_bridge(rig, tmp_path):
    result = await deploy_agent(_request(tmp_path))
    assert result["success"] is True, result
    assert result["record"] == {"link": "network"}
    assert rig.of("device", "add", "proxy") == []
    assert rig.of("project", "set") == []
    env = rig.files["/etc/taos/link.env"]
    assert f"TAOS_LINK_LLM=127.0.0.1:{rig.link.llm_port}" in env
    assert f"TAOS_LINK_CTL=127.0.0.1:{rig.link.ctl_port}" in env
    assert "TAOS_LINK_LLM_LISTEN=4000" in env and "TAOS_LINK_CTL_LISTEN=6969" in env
    checked = [c[-1] for c in rig.of("taos-link-check")]
    assert checked == ["4000", "6969"]
    override = rig.of("override", "eth0")[0]
    assert "security.mac_filtering=true" in override
    assert "security.ipv4_filtering=true" in override


@pytest.mark.asyncio
async def test_the_link_is_made_before_anything_is_installed(rig, tmp_path):
    await deploy_agent(_request(tmp_path))
    words = [" ".join(c) for c in rig.calls]
    linked = next(i for i, w in enumerate(words) if "taos-link-check" in w)
    apt = next(i for i, w in enumerate(words) if "apt-get" in w)
    assert next(i for i, w in enumerate(words) if "hostname -I" in w) < linked < apt


@pytest.mark.asyncio
async def test_a_refused_nic_filter_is_not_fatal(rig, tmp_path, caplog):
    rig.filters_refused = True
    result = await deploy_agent(_request(tmp_path))
    assert result["success"] is True
    assert "filter" in caplog.text


@pytest.mark.asyncio
async def test_a_deploying_container_stops_being_ours_afterwards(rig, tmp_path):
    await deploy_agent(_request(tmp_path))
    assert rig.link.directory._deploying == {}


def _break(rig, how):
    if how == "firewall":
        rig.blocked = True
    elif how == "no-systemd":
        rig.systemd = False
    else:
        rig.link.listeners._read = lambda card: None


REASONS = {"firewall": "firewall", "no-systemd": "systemd", "card": "network card"}


@pytest.mark.asyncio
@pytest.mark.parametrize("how", list(REASONS))
async def test_no_link_and_no_proxy_devices_fails_plainly_and_cleans_up(rig, tmp_path, how):
    _break(rig, how)
    result = await deploy_agent(_request(tmp_path))
    assert result["success"] is False
    assert REASONS[how] in result["error"]
    assert "proxy devices" in result["error"]
    assert result["error"].count("\n") == 0
    assert rig.exists is False, "the half-made container is removed"
    assert rig.of("device", "add", "proxy") == []
    assert rig.of("project", "set") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("project", [
    {"restricted": "true", "restricted.devices.proxy": "allow"},
    {"restricted": "false", "restricted.devices.proxy": ""},
    {"restricted": "", "restricted.devices.proxy": ""},
])
@pytest.mark.parametrize("how", list(REASONS))
async def test_a_machine_that_allows_proxy_devices_keeps_working(rig, tmp_path, project, how):
    _break(rig, how)
    rig.project = project
    result = await deploy_agent(_request(tmp_path))
    assert result["success"] is True, result
    assert result["record"] == {"link": None}, "a stale link on a redeploy is cleared"
    added = [c[5] for c in rig.of("device", "add", "proxy")]
    assert added == ["taos-proxy-litellm", "taos-proxy-taos"]
    assert rig.of("project", "set") == []
    words = [" ".join(c) for c in rig.calls]
    if how == "firewall":
        removed = next(i for i, w in enumerate(words) if "taos-link-remove" in w)
        first_add = next(i for i, w in enumerate(words) if "device add" in w and "proxy" in w)
        assert removed < first_add, "the forwarder must free the ports first"


@pytest.mark.asyncio
async def test_a_fallback_agent_keeps_no_address_filter(rig, tmp_path):
    """Nothing applies it again for a proxy-device agent after a new address."""
    _break(rig, "firewall")
    rig.project = {"restricted": "false", "restricted.devices.proxy": ""}
    assert (await deploy_agent(_request(tmp_path)))["success"] is True
    unset = rig.of("device", "unset", "security.ipv4_filtering")
    assert len(unset) == 1


@pytest.mark.asyncio
async def test_a_refused_device_never_changes_the_project(rig, tmp_path, monkeypatch):
    """The setting cannot be read and Incus then refuses the device."""
    rig.blocked = True
    real = rig.__call__

    async def unreadable(cmd, timeout=120):
        if cmd[1:3] == ["project", "get"]:
            rig.calls.append(cmd)
            return 1, "Error: not authorized"
        return await real(cmd, timeout)

    monkeypatch.setattr(containers, "_run", unreadable)
    result = await deploy_agent(_request(tmp_path))
    assert result["success"] is False
    assert rig.of("project", "set") == []


@pytest.mark.asyncio
async def test_without_a_link_the_refusal_still_changes_nothing(rig, tmp_path, monkeypatch):
    monkeypatch.setattr(link_mod, "_current", None)
    result = await deploy_agent(_request(tmp_path))
    assert result["success"] is False
    assert "Proxy devices are forbidden" in result["error"]
    assert rig.of("project", "set") == []


@pytest.mark.asyncio
async def test_a_remote_deploy_never_touches_the_link(rig, tmp_path):
    result = await deploy_agent(_request(tmp_path, remote="worker"))
    assert result["success"] is False
    assert rig.calls == []


def test_the_forwarder_units_listen_on_loopback_and_name_no_address():
    script = forwarder.install_script(
        {"TAOS_LINK_LLM": "10.1.2.1:7838", "TAOS_LINK_CTL": "10.1.2.1:6972",
         "TAOS_LINK_LLM_LISTEN": "4000", "TAOS_LINK_CTL_LISTEN": "6969"})
    assert "ListenStream=127.0.0.1:4000" in script
    assert "ListenStream=127.0.0.1:6969" in script
    assert "systemd-socket-proxyd ${TAOS_LINK_LLM}" in script
    assert "systemd-socket-proxyd ${TAOS_LINK_CTL}" in script
    assert script.count("10.1.2.1") == 2, "the target is only in link.env"
    assert script == forwarder.install_script(forwarder.parse_env(forwarder.env_text(
        {"TAOS_LINK_LLM": "10.1.2.1:7838", "TAOS_LINK_CTL": "10.1.2.1:6972",
         "TAOS_LINK_LLM_LISTEN": "4000", "TAOS_LINK_CTL_LISTEN": "6969"})))


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [TimeoutError(), asyncio.TimeoutError(), FileNotFoundError()])
async def test_a_command_that_hangs_is_a_refusal_not_a_failed_deploy(rig, tmp_path, monkeypatch, caplog, error):
    async def run(cmd, timeout=120):
        if "security.mac_filtering=true" in cmd or cmd[1:3] == ["project", "get"]:
            raise error
        return await rig(cmd, timeout)

    monkeypatch.setattr(containers, "_run", run)
    result = await deploy_agent(_request(tmp_path))
    assert result["success"] is True, result
    assert result["record"] == {"link": "network"}
    assert "filter" in caplog.text
    assert await connect.proxy_devices_allowed("user-999") is True, "unknown: Incus itself will say"
    assert "could not say" in await connect.proxy_devices_problem("user-999")


@pytest.mark.asyncio
@pytest.mark.parametrize("project,problem", [
    ({"restricted": "true", "restricted.devices.proxy": ""}, "does not allow"),
    ({"restricted": "true", "restricted.devices.proxy": "allow"}, None),
    ({"restricted": "", "restricted.devices.proxy": ""}, None),
])
async def test_agents_are_only_deleted_when_they_can_come_back(rig, project, problem):
    from tinyagentos.cluster.convert_to_lxc import why_agents_cannot_return

    rig.exists, rig.project = True, project
    said = await why_agents_cannot_return([{"name": rig.name, "state": "RUNNING"}])
    assert (said is None) if problem is None else (problem in said)
    assert rig.of("project", "set") == [] and rig.of("delete") == []
    assert "could not say" in await why_agents_cannot_return([{"name": "taos-agent-gone", "state": "RUNNING"}])
