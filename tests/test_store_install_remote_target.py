"""tsk-rb2dxa: a non-local target_remote for docker/pip is refused before any
installer runs.

The legacy install path runs DockerInstaller/PipInstaller on the CONTROLLER for
backend docker or pip, with no regard to the requested target_remote, so a
worker target installs the app on the wrong host and then records that host as
where it runs. The fix refuses a non-local target for the backends that can only
install on the controller today (docker, pip) with HTTP 409
{"reason": "target_not_supported"} before any installer runs.

These tests patch the installers the way test_non_model_manifest_uses_legacy_path
does, with a fake cluster manager that knows worker id "w1".
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tinyagentos.routes.store_install import _legacy_install
from tests.test_routes_store_install import (
    _make_installed_apps,
    _make_registry,
    _make_service_manifest,
)

pytestmark = pytest.mark.asyncio


def _fake_cluster(*workers: str) -> MagicMock:
    """A cluster manager that knows exactly the given worker ids."""
    known = {w: {"id": w} for w in workers}
    cluster = MagicMock()
    cluster.get_worker = MagicMock(side_effect=lambda wid: known.get(wid))
    return cluster


def _wire(client, manifest, *workers):
    client._transport.app.state.registry = _make_registry(manifest)
    client._transport.app.state.installed_apps = _make_installed_apps()
    client._transport.app.state.cluster_manager = _fake_cluster(*workers)


def _mock_installer():
    inst = MagicMock()
    inst.install = AsyncMock(return_value={"success": True, "host_port": 31234})
    inst.start = AsyncMock(return_value={"success": True})
    return inst


async def test_docker_with_worker_target_is_refused(client):
    """(a) docker service + a registered worker target -> 409, nothing installed."""
    svc = _make_service_manifest("svc-docker", method="docker")
    _wire(client, svc, "w1")
    inst = _mock_installer()
    with patch(
        "tinyagentos.installers.docker_installer.DockerInstaller",
        return_value=inst,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-docker",
            "target_remote": "w1",
        })
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["reason"] == "target_not_supported"
    assert "svc-docker" in body["error"]
    # No installer ran, nothing recorded.
    inst.install.assert_not_awaited()
    inst.start.assert_not_awaited()
    client._transport.app.state.installed_apps.install.assert_not_awaited()
    client._transport.app.state.installed_apps.update_runtime_location.assert_not_awaited()
    # The progress entry ends failed with the same message (tsk-rb2dxa).
    from tinyagentos.install_progress import get_global_store
    prog = getattr(client._transport.app.state, "install_progress_store", None) or get_global_store()
    entry = prog.list_by_app("svc-docker")[0]
    assert entry.state == "failed"
    assert entry.error == "svc-docker can only be installed on this controller for now"


async def test_pip_with_worker_target_is_refused(client):
    """(b) a pip manifest with a worker target is refused the same way."""
    svc = _make_service_manifest("svc-pip", method="pip")
    _wire(client, svc, "w1")
    inst = _mock_installer()
    with patch(
        "tinyagentos.installers.pip_installer.PipInstaller",
        return_value=inst,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-pip",
            "target_remote": "w1",
        })
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["reason"] == "target_not_supported"
    inst.install.assert_not_awaited()
    inst.start.assert_not_awaited()
    client._transport.app.state.installed_apps.install.assert_not_awaited()


async def test_docker_local_target_still_installs(client):
    """(c) control: the same docker manifest with target 'local' installs."""
    svc = _make_service_manifest("svc-docker-local", method="docker")
    _wire(client, svc, "w1")
    inst = _mock_installer()
    with patch(
        "tinyagentos.installers.docker_installer.DockerInstaller",
        return_value=inst,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-docker-local",
            "target_remote": "local",
        })
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "installed"
    inst.install.assert_awaited()


async def test_docker_without_target_still_installs(client):
    """(c2) control: no target_remote at all still installs on the controller."""
    svc = _make_service_manifest("svc-docker-notarget", method="docker")
    _wire(client, svc, "w1")
    inst = _mock_installer()
    with patch(
        "tinyagentos.installers.docker_installer.DockerInstaller",
        return_value=inst,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-docker-notarget",
        })
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "installed"
    inst.install.assert_awaited()


async def test_lxc_with_registered_remote_is_still_accepted(client):
    """(d) lxc on a registered incus remote is unchanged: it installs remotely."""
    svc = _make_service_manifest("svc-lxc", method="lxc")
    _wire(client, svc, "w1")
    mock_lxc = MagicMock()
    mock_lxc.install = AsyncMock(
        return_value={"success": True, "host_port": 31000, "container": "taos-svc-svc-lxc"},
    )

    async def _fake_remote_list():
        return [{"name": "w1"}]

    with patch("tinyagentos.routes.store_install.LXCInstaller", return_value=mock_lxc), patch(
        "tinyagentos.containers.remote_list", _fake_remote_list,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-lxc",
            "target_remote": "w1",
            "admin_password": "pw",
        })
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "installed"
    mock_lxc.install.assert_awaited()
    # The remote target is honoured, not refused.
    assert mock_lxc.install.call_args.kwargs.get("target_remote") == "w1"


@pytest.mark.parametrize("method, refused", [("docker", True), ("lxc", False)])
async def test_without_a_manifest_the_requests_own_method_counts(client, method, refused):
    """The backend of an app with no manifest is only known from its metadata."""
    client._transport.app.state.registry = MagicMock(get=MagicMock(return_value=None))
    client._transport.app.state.installed_apps = _make_installed_apps()
    client._transport.app.state.cluster_manager = _fake_cluster("w1")
    resp = await _legacy_install(
        MagicMock(app=client._transport.app),
        {"target_remote": "w1", "metadata": {"method": method}}, "svc-plain", "w1",
    )
    assert (b"target_not_supported" in resp.body) is refused, resp.body
