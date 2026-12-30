"""An app that left the catalogue: gone from the Store, still there and removable for who has it."""
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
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


@pytest_asyncio.fixture
async def left_behind(tmp_data_dir, tmp_path, monkeypatch):
    """Farfalle as an install from before leaves it: row without a name, folder and container."""
    catalog_dir = tmp_path / "catalog"
    (catalog_dir / "services").mkdir(parents=True)
    app = create_app(data_dir=tmp_data_dir, catalog_dir=catalog_dir)
    await app.state.metrics.init()
    await app.state.qmd_client.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    token = app.state.auth.create_session(user_id=app.state.auth.find_user("admin")["id"], long_lived=True)
    app.state.registry._write_installed([{"id": "farfalle", "version": "main", "state": "installed"}])
    folder = apps_dir_for(SimpleNamespace(app=app)) / "farfalle"
    folder.mkdir(parents=True)
    (folder / "docker-compose.yaml").write_text("services: {}\n")
    docker = SimpleNamespace(ran=[], code=0)

    async def fake_run(cmd, **kwargs):
        docker.ran.append(cmd)
        return docker.code, "permission denied" if docker.code else ""

    monkeypatch.setattr("tinyagentos.installers.docker_installer.run_cmd", fake_run)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           cookies={"taos_session": token}, event_hooks=csrf_event_hooks()) as client:
        yield SimpleNamespace(client=client, folder=folder, docker=docker, registry=app.state.registry)
    await app.state.metrics.close()
    await app.state.qmd_client.close()
    await app.state.http_client.aclose()


async def _row(client, path: str) -> dict | None:
    answer = await client.get(path)
    assert answer.status_code == 200
    return next((r for r in answer.json() if r["id"] == "farfalle"), None)


@pytest.mark.asyncio
async def test_it_stays_in_both_lists_with_its_name(left_behind):
    assert (await _row(left_behind.client, "/api/store/installed"))["name"] == "Farfalle"
    row = await _row(left_behind.client, "/api/store/catalog")
    assert (row["name"], row["installed"], row["retired"], row["update_available"]) == ("Farfalle", True, True, False)
    assert await _row(left_behind.client, "/api/store/catalog?type=service") == row
    assert await _row(left_behind.client, "/api/store/catalog?type=model") is None


@pytest.mark.asyncio
async def test_removing_it_stops_it_and_takes_it_off_both_lists(left_behind):
    removed = await left_behind.client.post("/api/store/uninstall", json={"app_id": "farfalle"})
    assert (removed.status_code, removed.json()["status"]) == (200, "uninstalled")
    compose = str(left_behind.folder / "docker-compose.yaml")
    assert left_behind.docker.ran == [["docker", "compose", "-f", compose, "down", "-v"]]
    assert not left_behind.folder.exists()
    assert await _row(left_behind.client, "/api/store/installed") is None
    assert await _row(left_behind.client, "/api/store/catalog") is None


@pytest.mark.asyncio
async def test_what_could_not_be_stopped_is_not_removed(left_behind):
    left_behind.docker.code = 1
    refused = await left_behind.client.post("/api/store/uninstall", json={"app_id": "farfalle"})
    assert refused.status_code == 502
    assert "could not be stopped" in refused.json()["error"]
    assert (left_behind.folder / "docker-compose.yaml").exists()
    assert await _row(left_behind.client, "/api/store/catalog") is not None
    left_behind.docker.code = 0
    assert (await left_behind.client.post("/api/store/uninstall", json={"app_id": "farfalle"})).status_code == 200


@pytest.mark.asyncio
async def test_a_second_install_without_a_manifest_keeps_the_name(left_behind):
    left_behind.registry._write_installed([{"id": "far-app", "version": "1", "state": "installed", "name": "Far App"}])
    left_behind.registry.mark_installed("far-app", "2")
    assert [(r["name"], r["version"]) for r in left_behind.registry.list_installed()] == [("Far App", "2")]
