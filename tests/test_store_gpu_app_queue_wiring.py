"""Store install of a GPU app wires it into the GPU queue: comfy-ctl sidecar
token in controller secrets, a gpu_engines config entry and a placement pin,
reversed on uninstall (headless -- no first-run window needed)."""

from __future__ import annotations

import stat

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
