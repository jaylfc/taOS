"""POST /api/models/download (single-file path) round 3 (SMALL b): the
drive-connected check is really tested. The download lands in the chosen home
(models_root(), read live) behind ``connected.require`` -- the same check every
other writer uses. When the drive holding that home is unplugged the download is
refused with a 409, not silently written to the empty mount-point folder on the
system disk.

Written red first; not run on this host (CI runs them). See work/orduod-plan.md.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
import yaml
from httpx import AsyncClient, ASGITransport

from storage_fakes import A_ID, FakeMachine
from taos_test_csrf import csrf_event_hooks
from tinyagentos.app import create_app


@pytest.fixture
def catalog(tmp_path):
    """One model with a single-file download variant (ollama backend, plain URL)."""
    d = tmp_path / "catalog" / "models" / "test-model"
    d.mkdir(parents=True)
    (d / "manifest.yaml").write_text(yaml.dump({
        "id": "test-model", "name": "Test Model", "type": "model",
        "version": "1.0.0", "description": "test",
        "capabilities": ["chat"],
        "variants": [{"id": "small", "name": "Small", "format": "gguf",
                      "size_mb": 100, "min_ram_mb": 512,
                      "download_url": "https://example.com/small.gguf",
                      "backend": ["ollama"]}],
        "hardware_tiers": {},
        "install": {"method": "download"},
    }))
    return tmp_path / "catalog"


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A simulated machine: fake lsblk/mount table, sandboxed env."""
    return FakeMachine(tmp_path, monkeypatch)


@pytest.fixture
def models_app(tmp_data_dir, catalog, machine):
    app = create_app(data_dir=tmp_data_dir, catalog_dir=catalog)
    return app


@pytest_asyncio.fixture
async def models_client(models_app):
    store = models_app.state.metrics
    if store._db is not None:
        await store.close()
    await store.init()
    await models_app.state.qmd_client.init()
    models_app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    _rec = models_app.state.auth.find_user("admin")
    _token = models_app.state.auth.create_session(user_id=_rec["id"] if _rec else "",
                                                  long_lived=True)
    transport = ASGITransport(app=models_app)
    async with AsyncClient(transport=transport, base_url="http://test",
                           cookies={"taos_session": _token},
                           event_hooks=csrf_event_hooks()) as c:
        yield c
    await store.close()
    await models_app.state.qmd_client.close()
    await models_app.state.http_client.aclose()


@pytest.mark.asyncio
class TestDownloadDriveCheck:
    async def test_download_is_refused_when_the_home_drive_is_unplugged(
        self, models_app, models_client, machine
    ):
        """The home sits on drive A; unplug A and the single-file download is
        refused with a 409, not written to the empty mount-point folder."""
        from tinyagentos.storage import homes

        # Store the models home on drive A (the way the set-home route does).
        home = machine.set_home("models", A_ID, machine.mount_a)
        assert homes.home_for("models") == home

        # Unplug the drive holding the home.
        machine.unplug(A_ID)

        resp = await models_client.post(
            "/api/models/download",
            json={"app_id": "test-model", "variant_id": "small"},
        )
        assert resp.status_code == 409, resp.text
        body = resp.json()
        assert "not connected" in body["error"].lower() or \
            "cannot check" in body["error"].lower(), body

    async def test_download_starts_when_the_home_drive_is_connected(
        self, models_app, models_client, machine
    ):
        """Control: with the drive plugged in, the same download starts (200)."""
        home = machine.set_home("models", A_ID, machine.mount_a)
        assert home.exists()

        resp = await models_client.post(
            "/api/models/download",
            json={"app_id": "test-model", "variant_id": "small"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["download_id"] == "test-model-small"