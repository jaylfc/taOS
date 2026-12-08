"""Card tsk-okbuf6: the deployer pushes a framework's bridge package.

When tinyagentos/scripts/<framework>_bridge/ exists, deploy_agent pushes
each .py module to /tmp/<framework>_bridge/ inside the container BEFORE
running the install script, so the script can copy the modules to their
final home and wire a systemd unit around them. Frameworks without a
bridge directory are untouched.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from tinyagentos.deployer import DeployRequest, deploy_agent, push_framework_bridge_dir


def _req(**overrides) -> DeployRequest:
    defaults = dict(
        name="test",
        framework="kilo",
        model=None,
        data_dir=Path("/tmp/taos-test-data"),
    )
    defaults.update(overrides)
    defaults["extra_config"] = {"agent_controller_port": 6972, **(defaults.get("extra_config") or {})}
    return DeployRequest(**defaults)


# ---------------------------------------------------------------------------
# The helper itself
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_push_framework_bridge_dir_pushes_each_module(tmp_path):
    scripts = tmp_path / "scripts"
    bridge = scripts / "kilo_bridge"
    bridge.mkdir(parents=True)
    for name in ("config.py", "events.py", "main.py", "__init__.py"):
        (bridge / name).write_text("# stub\n")
    (bridge / "notes.txt").write_text("not python\n")

    pushed = []

    async def fake_push(container, local, remote):
        pushed.append((Path(local).name, remote))
        return (0, "")

    async def fake_exec(container, cmd, **kwargs):
        return (0, "")

    with patch("tinyagentos.deployer.push_file", side_effect=fake_push), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=fake_exec):
        count = await push_framework_bridge_dir("taos-agent-test", scripts, "kilo")

    assert count == 4  # only .py files
    remotes = {remote for _, remote in pushed}
    assert remotes == {
        "/tmp/kilo_bridge/config.py",
        "/tmp/kilo_bridge/events.py",
        "/tmp/kilo_bridge/main.py",
        "/tmp/kilo_bridge/__init__.py",
    }


@pytest.mark.asyncio
async def test_push_framework_bridge_dir_absent_is_noop(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()

    async def boom(*args, **kwargs):
        raise AssertionError("push_file must not run without a bridge directory")

    with patch("tinyagentos.deployer.push_file", side_effect=boom):
        assert await push_framework_bridge_dir("taos-agent-test", scripts, "kilo") == 0


@pytest.mark.asyncio
async def test_push_framework_bridge_dir_empty_raises(tmp_path):
    scripts = tmp_path / "scripts"
    (scripts / "kilo_bridge").mkdir(parents=True)

    with pytest.raises(RuntimeError, match="no .py modules"):
        await push_framework_bridge_dir("taos-agent-test", scripts, "kilo")


@pytest.mark.asyncio
async def test_push_framework_bridge_dir_push_failure_raises(tmp_path):
    scripts = tmp_path / "scripts"
    bridge = scripts / "kilo_bridge"
    bridge.mkdir(parents=True)
    (bridge / "config.py").write_text("# stub\n")

    async def fail(container, local, remote):
        return (1, "incus: not found")

    async def fake_exec(container, cmd, **kwargs):
        return (0, "")

    with patch("tinyagentos.deployer.push_file", side_effect=fail), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=fake_exec):
        with pytest.raises(RuntimeError, match="Failed to push bridge module"):
            await push_framework_bridge_dir("taos-agent-test", scripts, "kilo")


@pytest.mark.asyncio
async def test_push_framework_bridge_dir_creates_target_dir_before_pushing(tmp_path):
    """The bridge dir is created in the container BEFORE the first module push.

    A fresh container has no /tmp/<framework>_bridge/, and incus file push
    fails on a missing target directory ("Failed to open target file"). The
    deployer must run ``mkdir -p /tmp/<framework>_bridge`` first. RED: on the
    pre-fix code no exec runs at all, so the mkdir command is never recorded
    and the ordering assertion fails.
    """
    scripts = tmp_path / "scripts"
    bridge = scripts / "kilo_bridge"
    bridge.mkdir(parents=True)
    (bridge / "config.py").write_text("# stub\n")

    order = []

    async def fake_exec(container, cmd, **kwargs):
        order.append(("exec", " ".join(cmd)))
        return (0, "")

    async def fake_push(container, local, remote):
        order.append(("push", remote))
        return (0, "")

    with patch("tinyagentos.deployer.push_file", side_effect=fake_push), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=fake_exec):
        count = await push_framework_bridge_dir("taos-agent-test", scripts, "kilo")

    assert count == 1
    mkdir_idx = [i for i, (kind, text) in enumerate(order)
                 if kind == "exec" and text == "mkdir -p /tmp/kilo_bridge"]
    assert mkdir_idx, f"no 'mkdir -p /tmp/kilo_bridge' exec before pushing: {order}"
    assert len(mkdir_idx) == 1, f"exactly one mkdir expected, got {len(mkdir_idx)}: {order}"
    first_push_idx = next(i for i, (kind, _) in enumerate(order) if kind == "push")
    assert mkdir_idx[0] < first_push_idx, (
        f"mkdir must precede the first push: {order}")


@pytest.mark.asyncio
async def test_push_framework_bridge_dir_mkdir_failure_raises_without_pushing(tmp_path):
    """A non-zero mkdir rc raises and no module is pushed.

    Keeps the function's contract: raises RuntimeError when the container-side
    setup fails, and never leaves a half-pushed bridge directory behind.
    """
    scripts = tmp_path / "scripts"
    bridge = scripts / "kilo_bridge"
    bridge.mkdir(parents=True)
    (bridge / "config.py").write_text("# stub\n")

    pushed = []

    async def failing_exec(container, cmd, **kwargs):
        return (1, "mkdir: cannot create directory")

    async def fake_push(container, local, remote):
        pushed.append(remote)
        return (0, "")

    with patch("tinyagentos.deployer.push_file", side_effect=fake_push), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=failing_exec):
        with pytest.raises(RuntimeError, match="Failed to create bridge dir"):
            await push_framework_bridge_dir("taos-agent-test", scripts, "kilo")

    assert pushed == [], f"no module may be pushed when mkdir fails: {pushed}"


# ---------------------------------------------------------------------------
# deploy_agent wiring: bridge modules land before the install script runs
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deployer_pushes_bridge_dir(tmp_path):
    """deploy_agent pushes the bridge modules, then the install script, in order."""
    req = _req(data_dir=tmp_path)
    order = []

    async def fake_exec(name, cmd, **kwargs):
        order.append(("exec", " ".join(cmd)))
        if "hostname -I" in " ".join(cmd):
            return (0, "10.0.0.5")
        return (0, "ok")

    async def fake_push(name, local, remote):
        order.append(("push", remote))
        return (0, "")

    async def fake_create(*args, **kwargs):
        return {"success": True, "name": "taos-agent-test"}

    with patch("tinyagentos.deployer.create_container", side_effect=fake_create), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=fake_exec), \
         patch("tinyagentos.deployer.push_file", side_effect=fake_push), \
         patch("tinyagentos.deployer.add_proxy_device",
               new_callable=AsyncMock, return_value={"success": True, "output": ""}):
        result = await deploy_agent(req)

    assert result["success"] is True
    pushes = [remote for kind, remote in order if kind == "push"]
    bridge_pushes = [p for p in pushes if p.startswith("/tmp/kilo_bridge/")]
    script_pushes = [p for p in pushes if p.startswith("/tmp/install_")]
    assert bridge_pushes, "bridge modules were not pushed"
    assert script_pushes, "install script was not pushed"
    # Every bridge module precedes the install script execution.
    exec_idx = next(i for i, (kind, _) in enumerate(order) if kind == "exec" and "install_kilo.sh" in _)
    assert all(order.index(("push", p)) < exec_idx for p in bridge_pushes)
    assert all(order.index(("push", p)) < exec_idx for p in script_pushes)


@pytest.mark.asyncio
async def test_deployer_without_bridge_dir_pushes_only_script(tmp_path):
    """A framework with no bridge directory keeps the old single-push path."""
    req = _req(framework="smolagents", data_dir=tmp_path)

    pushes = []

    async def fake_push(name, local, remote):
        pushes.append(remote)
        return (0, "")

    async def fake_exec(name, cmd, **kwargs):
        if "hostname -I" in " ".join(cmd):
            return (0, "10.0.0.5")
        return (0, "ok")

    async def fake_create(*args, **kwargs):
        return {"success": True, "name": "taos-agent-test"}

    with patch("tinyagentos.deployer.create_container", side_effect=fake_create), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=fake_exec), \
         patch("tinyagentos.deployer.push_file", side_effect=fake_push), \
         patch("tinyagentos.deployer.add_proxy_device",
               new_callable=AsyncMock, return_value={"success": True, "output": ""}):
        result = await deploy_agent(req)

    assert result["success"] is True
    assert not any(p.startswith("/tmp/smolagents_bridge/") for p in pushes)
