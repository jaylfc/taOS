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

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml

from tinyagentos.installers.lxc_installer import LXCInstaller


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


