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

from test_routes_store_install import (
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


def _wire_without_manifest(client, *workers):
    """No manifest: the backend comes from the request's own metadata."""
    client._transport.app.state.registry = MagicMock(get=MagicMock(return_value=None))
    client._transport.app.state.installed_apps = _make_installed_apps()
    client._transport.app.state.cluster_manager = _fake_cluster(*workers)


def _progress(client, app_id):
    from tinyagentos.install_progress import get_global_store
    store = getattr(client._transport.app.state, "install_progress_store", None) or get_global_store()
    return max(store.list_by_app(app_id), key=lambda e: e.started_at)


async def test_without_a_manifest_docker_with_worker_target_is_refused(client):
    _wire_without_manifest(client, "w1")
    inst = _mock_installer()
    with patch(
        "tinyagentos.installers.docker_installer.DockerInstaller",
        return_value=inst,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-plain-refused",
            "metadata": {"method": "docker"},
            "target_remote": "w1",
        })
    assert resp.status_code == 409, resp.text
    assert resp.json()["reason"] == "target_not_supported"
    inst.install.assert_not_awaited()
    # The progress entry gives the same reason as the answer.
    entry = _progress(client, "svc-plain-refused")
    assert entry.state == "failed"
    assert entry.error == resp.json()["error"]


async def test_without_a_manifest_a_successful_install_ends_installed(client):
    _wire_without_manifest(client, "w1")
    with patch(
        "tinyagentos.installers.docker_installer.DockerInstaller",
        return_value=_mock_installer(),
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-plain-ok",
            "metadata": {"method": "docker"},
        })
    assert resp.status_code == 200, resp.text
    entry = _progress(client, "svc-plain-ok")
    assert (entry.state, entry.error) == ("installed", None)


async def test_without_a_manifest_an_install_that_raises_ends_failed(client):
    """The entry must not stay in progress for ever."""
    _wire_without_manifest(client, "w1")
    client._transport.app.state.installed_apps.install = AsyncMock(side_effect=OSError("disk gone"))
    with patch(
        "tinyagentos.installers.docker_installer.DockerInstaller",
        return_value=_mock_installer(),
    ):
        with pytest.raises(OSError):
            await client.post("/api/store/install-v2", json={
                "manifest_id": "svc-plain-raises",
                "metadata": {"method": "docker"},
            })
    assert _progress(client, "svc-plain-raises").state == "failed"


async def test_without_a_manifest_lxc_still_places_on_the_worker(client):
    """The requests own method counts: lxc installs on the registered remote."""
    _wire_without_manifest(client, "w1")
    mock_lxc = MagicMock()
    mock_lxc.install = AsyncMock(return_value={"success": True, "host_port": 31000})

    async def _fake_remote_list():
        return [{"name": "w1"}]

    with patch("tinyagentos.routes.store_install.LXCInstaller", return_value=mock_lxc), patch(
        "tinyagentos.containers.remote_list", _fake_remote_list,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": "svc-plain-lxc",
            "metadata": {"method": "lxc"},
            "target_remote": "w1",
            "admin_password": "pw",
        })
    assert resp.status_code == 200, resp.text
    assert mock_lxc.install.call_args.kwargs.get("target_remote") == "w1"


@pytest.mark.parametrize("method, installer", [
    ("docker", "tinyagentos.installers.docker_installer.DockerInstaller"),
    ("pip", "tinyagentos.installers.pip_installer.PipInstaller"),
    ("lxc", "tinyagentos.routes.store_install.LXCInstaller"),
])
async def test_an_empty_target_means_this_controller(client, method, installer):
    """The manifest's default target counts only when the key is left out."""
    svc = _make_service_manifest(f"svc-default-{method}", method=method)
    svc.install["target_remote"] = "w1"
    _wire(client, svc, "w1")
    inst = _mock_installer()

    async def _fake_remote_list():
        return [{"name": "w1"}]

    with patch(installer, return_value=inst), patch(
        "tinyagentos.containers.remote_list", _fake_remote_list,
    ):
        resp = await client.post("/api/store/install-v2", json={
            "manifest_id": svc.id, "target_remote": "", "admin_password": "pw",
        })
    assert resp.status_code == 200, resp.text
    inst.install.assert_awaited()
    if method == "lxc":
        assert inst.install.call_args.kwargs["target_remote"] is None


@pytest.mark.parametrize("request_body, resolved", [({"target_remote": ""}, None), ({}, "w1")])
async def test_rkllama_follows_the_same_rule(client, request_body, resolved):
    svc = _make_service_manifest("svc-default-rkllama", method="rkllama")
    svc.install["target_remote"] = "w1"
    svc.variants = [{"id": "v1"}]
    _wire(client, svc, "w1")
    resolve_url = MagicMock(return_value="http://localhost:7833")
    with patch("tinyagentos.installers.rkllama_installer.RkllamaInstaller", return_value=_mock_installer()), patch(
        "tinyagentos.installers.rkllama_installer.resolve_rkllama_url", resolve_url,
    ):
        resp = await client.post("/api/store/install-v2", json={"manifest_id": svc.id, **request_body})
    assert resp.status_code == 200, resp.text
    resolve_url.assert_called_once_with(resolved)


async def test_an_omitted_target_takes_the_manifests_default(client):
    svc = _make_service_manifest("svc-default-omitted", method="docker")
    svc.install["target_remote"] = "w1"
    _wire(client, svc, "w1")
    resp = await client.post("/api/store/install-v2", json={"manifest_id": svc.id})
    assert resp.status_code == 409, resp.text
    assert resp.json()["reason"] == "target_not_supported"
