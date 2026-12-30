"""An app that left the catalogue: gone from the Store, still there and removable for who has it."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.app import create_app
from tinyagentos.installers.packaged import apps_dir_for


@pytest.mark.asyncio
class TestRemovedCatalogApp:
    async def test_catalog_has_no_farfalle(self, tmp_data_dir):
        catalog_dir = Path(__file__).resolve().parents[1] / "app-catalog"
        app = create_app(data_dir=tmp_data_dir, catalog_dir=catalog_dir)
        store = app.state.metrics
        if store._db is not None:
            await store.close()
        await store.init()
        await app.state.qmd_client.init()
        app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
        _rec = app.state.auth.find_user("admin")
        _token = app.state.auth.create_session(user_id=_rec["id"] if _rec else "", long_lived=True)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test", cookies={"taos_session": _token}, event_hooks=csrf_event_hooks()) as c:
            resp = await c.get("/api/store/catalog")
        await store.close()
        await app.state.qmd_client.close()
        await app.state.http_client.aclose()
        assert resp.status_code == 200
        ids = {a["id"] for a in resp.json()}
        assert "farfalle" not in ids
        assert not (catalog_dir / "services" / "farfalle" / "manifest.yaml").exists()

    async def test_installed_farfalle_still_listed_and_removable(self, tmp_data_dir, tmp_path, monkeypatch):
        catalog_dir = tmp_path / "catalog"
        (catalog_dir / "services").mkdir(parents=True)
        app = create_app(data_dir=tmp_data_dir, catalog_dir=catalog_dir)
        store = app.state.metrics
        if store._db is not None:
            await store.close()
        await store.init()
        await app.state.qmd_client.init()
        app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
        _rec = app.state.auth.find_user("admin")
        _token = app.state.auth.create_session(user_id=_rec["id"] if _rec else "", long_lived=True)
        # Installed while the Store had it: the row, the folder and the container.
        app.state.registry._write_installed([{"id": "farfalle", "version": "main", "state": "installed", "name": "Farfalle"}])
        folder = apps_dir_for(SimpleNamespace(app=app)) / "farfalle"
        folder.mkdir(parents=True)
        (folder / "docker-compose.yaml").write_text("services: {}\n")
        ran = []

        async def fake_run(cmd, **kwargs):
            ran.append(cmd)
            return 0, ""

        monkeypatch.setattr("tinyagentos.installers.docker_installer.run_cmd", fake_run)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test", cookies={"taos_session": _token}, event_hooks=csrf_event_hooks()) as c:
            listed = await c.get("/api/store/installed")
            removed = await c.post("/api/store/uninstall", json={"app_id": "farfalle"})
            listed_after = await c.get("/api/store/installed")
        await store.close()
        await app.state.qmd_client.close()
        await app.state.http_client.aclose()
        assert listed.status_code == 200
        rows = listed.json()
        match = [r for r in rows if r["id"] == "farfalle"]
        assert len(match) == 1
        assert match[0]["id"] == "farfalle"
        assert match[0]["name"] == "Farfalle"
        assert match[0].get("state") in ("installed", "stale")
        assert removed.status_code == 200
        assert removed.json()["status"] == "uninstalled"
        assert all(r["id"] != "farfalle" for r in listed_after.json())
        assert ran == [["docker", "compose", "-f", str(folder / "docker-compose.yaml"), "down", "-v"]]
        assert not folder.exists()
