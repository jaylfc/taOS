"""Store service apps listen on the loopback interface by default.

A Store service is opened through the controller's signed-in proxy at
``/apps/{id}/``, which reaches the app on ``127.0.0.1:<host_port>``. The
host side of the app's port must therefore be bound to 127.0.0.1, so the
raw port is not reachable from the LAN or the tailnet without a session.

These tests drive the real install route (``POST /api/store/install-v2``)
with the real DockerInstaller; only the docker CLI is stubbed. The compose
file the installer writes to disk is what is asserted on.
"""
from __future__ import annotations

import json
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from tinyagentos.installers import exposure_migration
from tinyagentos.installers.lxc_exposure import reconcile_lxc_apps
from tinyagentos.installers.lxc_installer import LXCInstaller
from tinyagentos.installers.port_exposure import set_lan_exposed


def _service_manifest(app_id: str) -> MagicMock:
    m = MagicMock()
    m.id = app_id
    m.type = "service"
    m.install = {
        "method": "docker",
        "image": "example/app:1.0",
        "ports": [8080, 9090],
    }
    m.requires = {}
    m.hardware_tiers = {}
    m.version = "1.0.0"
    return m


def _registry(manifest: MagicMock) -> MagicMock:
    reg = MagicMock()
    reg.get = MagicMock(side_effect=lambda i: manifest if i == manifest.id else None)
    reg.get_app = reg.get
    reg.mark_installed = MagicMock()
    reg.mark_uninstalled = MagicMock()
    reg.list_installed = MagicMock(return_value=[])
    reg.list_available = MagicMock(return_value=[])
    return reg


def _installed_apps() -> MagicMock:
    store = MagicMock()
    store.install = AsyncMock(return_value=None)
    store.uninstall = AsyncMock(return_value=True)
    store.list_installed = AsyncMock(return_value=[])
    store.get_runtime_location = AsyncMock(return_value=None)
    store.update_runtime_location = AsyncMock(return_value=None)
    store.remove_runtime_location = AsyncMock(return_value=None)
    return store


@pytest.mark.asyncio
async def test_store_docker_install_publishes_ports_on_loopback_only(client, tmp_path):
    app = client._transport.app
    apps_dir = tmp_path / "apps"
    app.state.apps_dir = apps_dir
    app.state.registry = _registry(_service_manifest("bindcheck"))
    app.state.installed_apps = _installed_apps()

    with patch(
        "tinyagentos.installers.docker_installer.run_cmd",
        new=AsyncMock(return_value=(0, "")),
    ):
        resp = await client.post(
            "/api/store/install-v2", json={"manifest_id": "bindcheck"},
        )
    assert resp.status_code == 200, resp.text

    compose = yaml.safe_load((apps_dir / "bindcheck" / "docker-compose.yaml").read_text())
    ports = compose["services"]["bindcheck"]["ports"]
    assert len(ports) == 2
    for entry in ports:
        assert str(entry).startswith("127.0.0.1:"), (
            f"published port {entry!r} has no loopback bind address, so it "
            "listens on every interface without the sign-in gate"
        )
    # The recorded runtime location is the loopback port the proxy uses.
    call = app.state.installed_apps.update_runtime_location.await_args
    assert call.kwargs["host"] == "127.0.0.1"
    assert str(ports[0]).split(":")[1] == str(call.kwargs["port"])


def _lxc_patches(proxy: AsyncMock):
    return (
        patch(
            "tinyagentos.installers.lxc_installer.containers.container_exists",
            new_callable=AsyncMock, return_value=False,
        ),
        patch(
            "tinyagentos.installers.lxc_installer.containers.create_container",
            new_callable=AsyncMock, return_value={"success": True},
        ),
        patch(
            "tinyagentos.installers.lxc_installer.containers.exec_in_container",
            new_callable=AsyncMock, return_value=(0, "10.0.0.2"),
        ),
        patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device", new=proxy),
        patch("tinyagentos.installers.lxc_installer.allocate_host_port", return_value=31500),
    )


@pytest.mark.asyncio
async def test_local_lxc_service_proxy_listens_on_loopback():
    proxy = AsyncMock(return_value={"success": True})
    p = _lxc_patches(proxy)
    with p[0], p[1], p[2], p[3], p[4]:
        await LXCInstaller().install(
            "gitea",
            {"method": "lxc", "image": "images:debian/bookworm", "gitea_version": "1.22.6"},
            admin_password="pw-for-test",
            taos_username="admin",
        )
    listen = proxy.await_args.kwargs["listen"]
    assert listen == "tcp:127.0.0.1:31500", listen


# ---------------------------------------------------------------------------
# Upgrade: installs made before the loopback default
# ---------------------------------------------------------------------------

def _old_install(apps_dir, app_id="searxng", ports=("36130:8080",)):
    app_dir = apps_dir / app_id
    app_dir.mkdir(parents=True)
    path = app_dir / "docker-compose.yaml"
    path.write_text(yaml.dump({"services": {
        app_id: {"image": "searxng/searxng:latest", "ports": list(ports)},
        "db": {"image": "postgres:16"},
    }}))
    os.chmod(path, 0o600)
    return path


def _first_bind(compose_path: str) -> str:
    with open(compose_path) as fh:
        compose = yaml.safe_load(fh)
    first = next(sv["ports"][0] for sv in compose["services"].values() if sv.get("ports"))
    return str(first).split(":")[0] if str(first).count(":") == 2 else "0.0.0.0"


class _DockerCli:
    """Stands in for the docker CLI (stderr merged into stdout, like run_cmd).

    ``states`` is the container state each ``ps`` call reports, last one
    repeating; ``url`` is what a running container publishes; ``up``
    recreates it from the compose file on disk."""

    def __init__(self, states=("running",), url="0.0.0.0", fail_up=0):
        self.states, self.url, self.fail_up = list(states), url, fail_up
        self.calls: list[list[str]] = []

    async def __call__(self, cmd, cwd=None, **_):
        self.calls.append(cmd)
        if "ps" in cmd:
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            if state == "none":
                return 0, ""
            pubs = [
                {"URL": self.url, "TargetPort": 8080, "PublishedPort": 36130, "Protocol": "tcp"},
                {"URL": "", "TargetPort": 5432, "PublishedPort": 0, "Protocol": "tcp"},
            ] if state == "running" else []
            row = {"Service": "app", "State": state, "Publishers": pubs}
            warning = 'time="x" level=warning msg="a compose warning on stderr"\n'
            return 0, warning + json.dumps(row) + "\n"
        if "up" in cmd:
            if self.fail_up:
                self.fail_up -= 1
                return 1, "Cannot connect to the Docker daemon"
            self.url = _first_bind(cmd[3])
        return 0, ""

    def ups(self):
        return [c for c in self.calls if "up" in c]


def _which():
    return patch("tinyagentos.installers.exposure_migration.shutil.which", return_value="/usr/bin/x")


@pytest.mark.asyncio
async def test_upgrade_moves_running_old_install_to_loopback_same_port(tmp_path):
    apps_dir = tmp_path / "apps"
    path = _old_install(apps_dir)
    cli = _DockerCli()
    state = SimpleNamespace(apps_dir=apps_dir, installed_apps=None)
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which():
        report = await exposure_migration.run_port_exposure_migration(state)

    compose = yaml.safe_load(path.read_text())
    assert compose["services"]["searxng"]["ports"] == ["127.0.0.1:36130:8080"]
    assert "ports" not in compose["services"]["db"]
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    # Recreated without pulling: the migration never upgrades an image.
    assert cli.ups() == [["docker", "compose", "-f", str(path), "up", "-d", "--pull", "never"]]
    assert report["docker"][0]["recreated"] is True
    assert cli.url == "127.0.0.1"

    # Second start: the live container already matches, nothing recreated.
    cli.calls.clear()
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which():
        report = await exposure_migration.run_port_exposure_migration(state)
    assert cli.ups() == []
    assert report["docker"][0]["changed"] is False


def _legacy(folder):
    return patch("tinyagentos.installers.exposure_migration.legacy_apps_dir", return_value=folder)


@pytest.mark.asyncio
async def test_an_app_in_the_old_apps_folder_is_moved_too(tmp_path):
    legacy = tmp_path / "install" / "apps"
    path = _old_install(legacy)
    cli = _DockerCli(fail_up=1)
    state = SimpleNamespace(apps_dir=tmp_path / "data" / "apps", installed_apps=None)
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which(), _legacy(legacy), \
         patch("tinyagentos.installers.exposure_migration.DOCKER_RETRY_DELAYS", (0,)):
        report = await exposure_migration.run_port_exposure_migration(state)
        assert exposure_migration.docker_app_dir(state, "searxng") == path.parent
    assert len(cli.ups()) == 2 and cli.url == "127.0.0.1"
    assert [(r["app_id"], r["success"]) for r in report["docker"]] == [("searxng", True)]


@pytest.mark.asyncio
async def test_an_app_in_both_folders_is_applied_once_from_the_current_one(tmp_path):
    current, legacy = tmp_path / "data" / "apps", tmp_path / "install" / "apps"
    path, old = _old_install(current), _old_install(legacy)
    before = old.read_text()
    cli = _DockerCli()
    state = SimpleNamespace(apps_dir=current, installed_apps=None)
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which(), _legacy(legacy):
        report = await exposure_migration.run_port_exposure_migration(state)
        assert exposure_migration.docker_app_dir(state, "searxng") == path.parent
    assert [c[3] for c in cli.ups()] == [str(path)]
    assert len(report["docker"]) == 1 and old.read_text() == before


@pytest.mark.asyncio
async def test_one_folder_that_is_both_is_applied_once(tmp_path):
    apps = tmp_path / "apps"
    _old_install(apps)
    cli = _DockerCli()
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which(), _legacy(apps):
        report = await exposure_migration.run_port_exposure_migration(
            SimpleNamespace(apps_dir=apps, installed_apps=None))
    assert len(cli.ups()) == 1 and len(report["docker"]) == 1


@pytest.mark.asyncio
async def test_a_failed_recreate_is_retried_from_the_live_state(tmp_path):
    """The file is rewritten on the first pass but the recreate fails (Docker
    not up yet). The next attempt must still see the container on 0.0.0.0
    and recreate it, not trust the already-rewritten file."""
    apps_dir = tmp_path / "apps"
    _old_install(apps_dir)
    cli = _DockerCli(fail_up=1)
    state = SimpleNamespace(apps_dir=apps_dir, installed_apps=None)
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which(), \
         patch("tinyagentos.installers.exposure_migration.DOCKER_RETRY_DELAYS", (0,)):
        report = await exposure_migration.run_port_exposure_migration(state)
    assert len(cli.ups()) == 2
    assert cli.url == "127.0.0.1"
    assert report["docker"][0]["success"] is True


@pytest.mark.asyncio
async def test_upgrade_leaves_a_stopped_app_stopped(tmp_path):
    apps_dir = tmp_path / "apps"
    path = _old_install(apps_dir)
    cli = _DockerCli(states=("exited",))
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which():
        results = await exposure_migration.narrow_docker_apps(apps_dir)
    assert yaml.safe_load(path.read_text())["services"]["searxng"]["ports"] == ["127.0.0.1:36130:8080"]
    assert cli.ups() == []
    assert results[0]["pending"] is True


@pytest.mark.asyncio
async def test_a_container_docker_starts_late_is_still_recreated(tmp_path):
    """At boot the container exists but Docker has not started it yet; when
    it comes up on the old address the retry must recreate it."""
    apps_dir = tmp_path / "apps"
    _old_install(apps_dir)
    cli = _DockerCli(states=("created", "running"))
    state = SimpleNamespace(apps_dir=apps_dir, installed_apps=None)
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which(), \
         patch("tinyagentos.installers.exposure_migration.DOCKER_RETRY_DELAYS", (0,)):
        report = await exposure_migration.run_port_exposure_migration(state)
    assert len(cli.ups()) == 1
    assert cli.url == "127.0.0.1"
    assert report["docker"][0]["recreated"] is True


@pytest.mark.asyncio
async def test_upgrade_keeps_an_app_the_owner_opened(tmp_path):
    apps_dir = tmp_path / "apps"
    path = _old_install(apps_dir, app_id="jellyfin", ports=("31000:8096",))
    set_lan_exposed(apps_dir / "jellyfin", True)
    cli = _DockerCli(url="0.0.0.0")
    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli), _which():
        await exposure_migration.narrow_docker_apps(apps_dir)
    assert yaml.safe_load(path.read_text())["services"]["jellyfin"]["ports"] == ["31000:8096"]
    assert cli.ups() == []


def _incus(listing):
    cmds: list[list[str]] = []

    async def fake_run(cmd, timeout=120):
        cmds.append(cmd)
        if cmd[:2] == ["incus", "list"]:
            return 0, json.dumps(listing)
        return 0, ""
    return cmds, fake_run


def _lxc_env(fake_run):
    return (
        patch("tinyagentos.installers.lxc_exposure.containers._run", new=fake_run),
        patch("tinyagentos.installers.lxc_exposure.shutil.which", return_value="/usr/bin/incus"),
    )


_LXC_LISTING = [
    {"name": "taos-svc-gitea", "project": "default", "config": {}, "devices": {
        "gitea-http": {"type": "proxy", "listen": "tcp:0.0.0.0:31500",
                       "connect": "tcp:127.0.0.1:3000"},
        "root": {"type": "disk", "path": "/"},
    }},
    {"name": "taos-svc-opened", "project": "default", "config": {"user.taos-lan": "true"},
     "devices": {"opened-http": {"type": "proxy", "listen": "tcp:0.0.0.0:31700",
                                 "connect": "tcp:127.0.0.1:80"}}},
    {"name": "taos-svc-other", "project": "default", "config": {}, "devices": {
        "other-http": {"type": "proxy", "listen": "tcp:0.0.0.0:31600",
                       "connect": "tcp:127.0.0.1:80"},
    }},
    {"name": "taos-agent-helper", "project": "default", "config": {}, "devices": {
        "taos-proxy-litellm": {"type": "proxy", "listen": "tcp:0.0.0.0:4000",
                               "connect": "tcp:127.0.0.1:7900", "bind": "instance"},
    }},
]


@pytest.mark.asyncio
async def test_upgrade_narrows_only_recorded_local_lxc_apps_and_keeps_opened_ones():
    cmds, fake_run = _incus(_LXC_LISTING)
    p = _lxc_env(fake_run)
    with p[0], p[1]:
        results = await reconcile_lxc_apps({"gitea", "opened"})
    sets = [c for c in cmds if c[:4] == ["incus", "config", "device", "set"]]
    assert sets == [["incus", "config", "device", "set", "taos-svc-gitea", "gitea-http",
                     "listen=tcp:127.0.0.1:31500", "--project", "default"]]
    assert results[0]["success"] is True


# ---------------------------------------------------------------------------
# Owner opt-in route
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_owner_can_open_and_close_an_app(client, tmp_path):
    app = client._transport.app
    apps_dir = tmp_path / "apps"
    app.state.apps_dir = apps_dir
    path = _old_install(apps_dir, ports=("127.0.0.1:36130:8080",))
    cli = _DockerCli(url="127.0.0.1")

    with patch("tinyagentos.installers.port_exposure.run_cmd", new=cli):
        r = await client.get("/api/apps/searxng/network")
        assert r.status_code == 200 and r.json()["lan"] is False
        r = await client.put("/api/apps/searxng/network", json={"lan": True})
        assert r.status_code == 200, r.text
        assert yaml.safe_load(path.read_text())["services"]["searxng"]["ports"] == ["0.0.0.0:36130:8080"]
        r = await client.put("/api/apps/searxng/network", json={"lan": False})
        assert r.status_code == 200, r.text
    assert yaml.safe_load(path.read_text())["services"]["searxng"]["ports"] == ["127.0.0.1:36130:8080"]

    r = await client.put("/api/apps/searxng/network", json={"lan": "yes"})
    assert r.status_code == 400
    r = await client.get("/api/apps/..%2Fetc/network")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_member_cannot_open_an_app(client, tmp_path):
    app = client._transport.app
    apps_dir = tmp_path / "apps"
    app.state.apps_dir = apps_dir
    _old_install(apps_dir, ports=("127.0.0.1:36130:8080",))
    auth_mgr = app.state.auth
    code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite("member", code, "Test Member", "", "memberpass123")
    token = auth_mgr.create_session(user_id=auth_mgr.find_user("member")["id"], long_lived=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           cookies={"taos_session": token}) as member:
        r = await member.get("/api/apps/searxng/network")
    assert r.status_code == 403
    assert not (apps_dir / "searxng" / ".taos-network.json").exists()


@pytest.mark.asyncio
async def test_owner_can_open_a_local_lxc_app(client):
    app = client._transport.app
    store = _installed_apps()
    store.list_installed = AsyncMock(return_value=[{"app_id": "gitea"}])
    store.get_runtime_location = AsyncMock(return_value={
        "runtime_host": "127.0.0.1", "runtime_port": 31500, "backend": "lxc"})
    app.state.installed_apps = store
    listing = [dict(_LXC_LISTING[0], devices={"gitea-http": {
        "type": "proxy", "listen": "tcp:127.0.0.1:31500", "connect": "tcp:127.0.0.1:3000"}})]
    cmds, fake_run = _incus(listing)
    p = _lxc_env(fake_run)
    with p[0], p[1]:
        r = await client.get("/api/apps/gitea/network")
        assert r.status_code == 200 and r.json()["lan"] is False
        r = await client.put("/api/apps/gitea/network", json={"lan": True})
    assert r.status_code == 200, r.text
    assert ["incus", "config", "set", "taos-svc-gitea", "user.taos-lan=true",
            "--project", "default"] in cmds
    assert ["incus", "config", "device", "set", "taos-svc-gitea", "gitea-http",
            "listen=tcp:0.0.0.0:31500", "--project", "default"] in cmds


_GENERIC = {"method": "lxc", "image": "images:debian/bookworm", "service_name": "taosr1",
            "ports": [8080], "ui_port": 8080, "ui_path": "/", "state_paths": ["/var/lib/taosr1"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("config", [_GENERIC, {k: v for k, v in _GENERIC.items() if k != "ports"}])
async def test_local_generic_lxc_service_listens_on_loopback(config):
    """Both generic-service paths (declared ports, ui_port only)."""
    proxy = AsyncMock(return_value={"success": True})
    p = _lxc_patches(proxy)
    with p[0], p[1], p[2], p[3], p[4]:
        await LXCInstaller().install("taosr1", config, admin_password="pw", taos_username="jay")
    assert proxy.await_args.kwargs["listen"] == "tcp:127.0.0.1:31500"
