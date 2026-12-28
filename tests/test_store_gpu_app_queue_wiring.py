"""Store install of a GPU app wires it into the GPU queue: comfy-ctl sidecar
token in controller secrets, a gpu_engines config entry and a placement pin,
reversed on uninstall (headless -- no first-run window needed)."""

from __future__ import annotations

import stat
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient

from tinyagentos.gpu_queue_wiring import wire_install, wire_uninstall
from tinyagentos.registry import AppManifest

pytestmark = pytest.mark.csrf_bypass

APP_ID = "comfyui"
CARD = "GPU-test-3090"
SECRET_NAME = "comfy-ctl-comfyui"


@pytest_asyncio.fixture
async def authed_client(app):
    """Authenticated test client against a fresh app (admin session)."""
    await app.state.secrets.init()
    await app.state.gpu_placement_store.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"]
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    app.state._startup_complete = True
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
    ) as c:
        yield c, app


def _manifest() -> AppManifest:
    return AppManifest.model_validate(
        {
            "id": APP_ID,
            "name": "ComfyUI",
            "type": "service",
            "version": "0.3.0",
            "gpu_queue": {"kind": "comfyui", "port": 8188, "ctl": {"port": 30189}},
        }
    )


def _engines(config_yaml: str) -> list[dict]:
    data = yaml.safe_load(config_yaml)
    return list((data or {}).get("server", {}).get("gpu_engines") or [])


@pytest.mark.asyncio
async def test_store_install_wires_gpu_queue(authed_client):
    client, app_obj = authed_client
    app_state = app_obj.state

    wired = await wire_install(app_obj, _manifest(), APP_ID, CARD)
    assert wired["wired"] is True
    assert wired["secret_name"] == SECRET_NAME

    # controller has a gpu_engines entry (url, ctl_url, ctl_token_secret, gpu)
    resp = await client.get("/api/config")
    assert resp.status_code == 200, resp.text
    engines = _engines(resp.json()["yaml"])
    entry = next((e for e in engines if e.get("name") == APP_ID), None)
    assert entry is not None, engines
    assert entry["url"] == "http://127.0.0.1:8188"
    assert entry["ctl_url"] == "http://127.0.0.1:30189"
    assert entry["ctl_token_secret"] == SECRET_NAME
    assert entry["gpu"] == CARD

    # stored ctl token secret (read back plaintext via the secrets API)
    resp = await client.get(f"/api/secrets/{SECRET_NAME}")
    assert resp.status_code == 200, resp.text
    assert resp.json()["value"] == wired["token"]

    # token file written mode 0600 for the sidecar
    token_file = app_state.data_dir / "comfy-ctl" / f"{APP_ID}.token"
    assert token_file.exists()
    mode = stat.S_IMODE(token_file.stat().st_mode)
    assert mode == 0o600, oct(mode)
    assert token_file.read_text(encoding="utf-8").strip() == wired["token"]

    # sidecar provisioning for the app group: env file + systemd unit
    env_file = app_state.data_dir / "comfy-ctl" / f"{APP_ID}.env"
    assert env_file.exists()
    assert f"COMFY_CTL_TOKEN_FILE={token_file}" in env_file.read_text(encoding="utf-8")
    assert f"COMFY_CTL_LISTEN_PORT=30189" in env_file.read_text(encoding="utf-8")
    unit_file = app_state.data_dir / "comfy-ctl" / f"comfy-ctl@{APP_ID}.service"
    assert unit_file.exists()
    assert "comfy_ctl.py" in unit_file.read_text(encoding="utf-8")

    # placement row for the engine pinned to the granted card
    placement = await app_state.gpu_placement_store.get("engine", APP_ID)
    assert placement.gpus == (CARD,)


@pytest.mark.asyncio
async def test_store_uninstall_reverses_gpu_queue_wiring(authed_client):
    client, app_obj = authed_client
    app_state = app_obj.state

    await wire_install(app_obj, _manifest(), APP_ID, CARD)

    await wire_uninstall(app_obj, APP_ID)

    # gpu_engines entry gone
    resp = await client.get("/api/config")
    assert resp.status_code == 200, resp.text
    assert not any(e.get("name") == APP_ID for e in _engines(resp.json()["yaml"]))

    # ctl token secret gone
    resp = await client.get(f"/api/secrets/{SECRET_NAME}")
    assert resp.status_code == 404, resp.text

    # token file removed
    token_file = app_state.data_dir / "comfy-ctl" / f"{APP_ID}.token"
    assert not token_file.exists()

    # sidecar files removed too
    assert not (app_state.data_dir / "comfy-ctl" / f"{APP_ID}.env").exists()
    assert not (app_state.data_dir / "comfy-ctl" / f"comfy-ctl@{APP_ID}.service").exists()

    # placement row gone (back to default: any card)
    placement = await app_state.gpu_placement_store.get("engine", APP_ID)
    assert placement.is_any


@pytest.mark.asyncio
async def test_manifest_without_gpu_queue_wires_nothing(authed_client, app):
    plain = AppManifest.model_validate(
        {"id": "other", "name": "Other", "type": "service", "version": "1.0.0"}
    )
    wired = await wire_install(app, plain, "other", CARD)
    assert wired == {"wired": False}
    client, _ = authed_client
    resp = await client.get("/api/config")
    assert resp.status_code == 200, resp.text
    assert not any(e.get("name") == "other" for e in _engines(resp.json()["yaml"]))
    # No side effects at all: no secret, no token file, no placement row.
    resp = await client.get("/api/secrets/comfy-ctl-other")
    assert resp.status_code == 404, resp.text
    token_file = app.state.data_dir / "comfy-ctl" / "other.token"
    assert not token_file.exists()
    placement = await app.state.gpu_placement_store.get("engine", "other")
    assert placement.is_any


@pytest.mark.asyncio
async def test_store_install_route_passes_granted_card(authed_client, app):
    """Driving install-v2 must forward the granted card to wire_install."""
    client, app_obj = authed_client
    await app_obj.state.installed_apps.init()
    manifest = _manifest()
    reg = MagicMock()
    reg.get = MagicMock(return_value=manifest)
    reg.mark_installed = MagicMock()
    app_obj.state.registry = reg

    wired_calls: list[tuple[str, str]] = []

    async def fake_wire_install(a, m, aid, card):
        wired_calls.append((aid, card))
        return {
            "wired": True,
            "app_id": aid,
            "kind": "comfyui",
            "card": card,
            "secret_name": SECRET_NAME,
        }

    with patch(
        "tinyagentos.routes.store_install.license_gate.enforce", new=AsyncMock(return_value=None)
    ), patch(
        "tinyagentos.routes.store_install.run_packaged_install",
        new=AsyncMock(return_value={"success": True, "host_port": 31000}),
    ), patch("tinyagentos.gpu_queue_wiring.wire_install", new=fake_wire_install):
        r = await client.post(
            "/api/store/install-v2",
            json={"manifest_id": APP_ID, "card": CARD, "accepted": True},
        )
    assert r.status_code == 200, r.text
    assert wired_calls == [(APP_ID, CARD)], wired_calls
    body = r.json()
    assert body["gpu_queue"]["joins_queue"] is True
    assert body["gpu_queue"]["card"] == CARD
    assert "joins the GPU queue" in body["gpu_queue"]["consent"]


@pytest.mark.asyncio
async def test_store_install_route_refuses_without_granted_card(authed_client, app):
    client, app_obj = authed_client
    await app_obj.state.installed_apps.init()
    manifest = _manifest()
    reg = MagicMock()
    reg.get = MagicMock(return_value=manifest)
    app_obj.state.registry = reg

    with patch(
        "tinyagentos.routes.store_install.license_gate.enforce", new=AsyncMock(return_value=None)
    ), patch(
        "tinyagentos.routes.store_install.run_packaged_install",
        new=AsyncMock(return_value={"success": True}),
    ), patch("tinyagentos.gpu_queue_wiring.wire_install", new=AsyncMock()):
        r = await client.post(
            "/api/store/install-v2",
            json={"manifest_id": APP_ID, "accepted": True},
        )
    assert r.status_code == 422, r.text
    assert r.json()["needs_gpu_queue_card"] is True


@pytest.mark.asyncio
async def test_store_install_route_surfaces_wiring_failure(authed_client, app):
    client, app_obj = authed_client
    await app_obj.state.installed_apps.init()
    manifest = _manifest()
    reg = MagicMock()
    reg.get = MagicMock(return_value=manifest)
    app_obj.state.registry = reg

    async def boom(a, m, aid, card):
        raise RuntimeError("secret backend down")

    with patch(
        "tinyagentos.routes.store_install.license_gate.enforce", new=AsyncMock(return_value=None)
    ), patch(
        "tinyagentos.routes.store_install.run_packaged_install",
        new=AsyncMock(return_value={"success": True}),
    ), patch("tinyagentos.gpu_queue_wiring.wire_install", new=boom):
        r = await client.post(
            "/api/store/install-v2",
            json={"manifest_id": APP_ID, "card": CARD, "accepted": True},
        )
    assert r.status_code == 500, r.text


@pytest.mark.asyncio
async def test_store_uninstall_route_surfaces_wiring_failure(authed_client, app):
    client, app_obj = authed_client
    await app_obj.state.installed_apps.init()
    manifest = _manifest()
    reg = MagicMock()
    reg.get = MagicMock(return_value=manifest)
    app_obj.state.registry = reg

    async def boom(a, aid):
        raise RuntimeError("secret delete failed")

    with patch(
        "tinyagentos.routes.store_install.license_gate.enforce", new=AsyncMock(return_value=None)
    ), patch("tinyagentos.gpu_queue_wiring.wire_uninstall", new=boom):
        r = await client.post("/api/store/uninstall-v2", json={"app_id": APP_ID})
    assert r.status_code == 500, r.text
