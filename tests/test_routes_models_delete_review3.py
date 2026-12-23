"""DELETE /api/models/{model_id} round 3: search every models root (a web-app
download lands in the chosen home, not the legacy data/models folder), match a
file to the model exactly (the ``{model_id}*`` prefix also caught a different
model whose id begins with this one), check the drive is connected before
deleting, and answer honestly when there was nothing to delete.

Written red first; not run on this host (CI runs them). See work/orduod-plan.md.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
import yaml
from httpx import AsyncClient, ASGITransport

from tinyagentos.app import create_app
from taos_test_csrf import csrf_event_hooks


@pytest.fixture
def catalog(tmp_path):
    """Two models whose ids share a prefix: test-model and test-model-extra."""
    for mid in ("test-model", "test-model-extra"):
        d = tmp_path / "catalog" / "models" / mid
        d.mkdir(parents=True)
        (d / "manifest.yaml").write_text(yaml.dump({
            "id": mid, "name": mid.title(), "type": "model",
            "version": "1.0.0", "description": "test",
            "capabilities": ["chat"],
            "variants": [{"id": "small", "name": "Small", "format": "gguf",
                          "size_mb": 100, "min_ram_mb": 512,
                          "download_url": "https://example.com/x.gguf",
                          "backend": ["ollama"]}],
            "hardware_tiers": {},
            "install": {"method": "download"},
        }))
    return tmp_path / "catalog"


@pytest.fixture
def models_app(tmp_data_dir, catalog, tmp_path, monkeypatch):
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    shared_root = tmp_path / "models-shared"
    shared_root.mkdir()
    monkeypatch.setenv("TAOS_MODELS_ROOT", str(shared_root))
    # Sandbox the stored homes file so a test that records a home (or a write
    # through the route) never touches the project's real data/ directory,
    # which the conftest data-mutation guard fails on.
    monkeypatch.setenv("TAOS_STORAGE_HOMES_FILE", str(tmp_path / "storage-homes.json"))
    app = create_app(data_dir=tmp_data_dir, catalog_dir=catalog)
    app.state.models_dir = models_dir
    app.state.models_root = shared_root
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
    _token = models_app.state.auth.create_session(user_id=_rec["id"] if _rec else "", long_lived=True)
    transport = ASGITransport(app=models_app)
    async with AsyncClient(transport=transport, base_url="http://test",
                           cookies={"taos_session": _token}, event_hooks=csrf_event_hooks()) as c:
        yield c
    await store.close()
    await models_app.state.qmd_client.close()
    await models_app.state.http_client.aclose()


@pytest.mark.asyncio
class TestDeleteAcrossRoots:
    async def test_a_file_in_the_shared_root_is_deleted(self, models_app, models_client):
        """A web-app download lands in the shared layout root, not the legacy
        data/models folder. The old code globbed only the legacy folder, so it
        answered "deleted" while the file stayed on disk."""
        shared = models_app.state.models_root
        f = shared / "test-model-small.gguf"
        f.write_bytes(b"x" * 100)

        resp = await models_client.delete("/api/models/test-model")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "deleted"
        assert "test-model-small.gguf" in data["deleted_files"]
        assert not f.exists(), "the file in the shared root must be deleted"

    async def test_a_file_in_a_stored_home_is_deleted(self, models_app, models_client, tmp_path):
        """A file under a stored models home (what a web download writes) is
        found and deleted, not just files under the legacy folder."""
        from tinyagentos.storage import homes

        home = tmp_path / "stored-home"
        home.mkdir()
        (home / "test-model-small.gguf").write_bytes(b"x" * 100)
        # Record the home so models_root() (and thus the scan) includes it.
        homes.set_home("models", home, area_id="test-area", mount_point=str(home))

        resp = await models_client.delete("/api/models/test-model")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "deleted"
        assert "test-model-small.gguf" in data["deleted_files"]
        assert not (home / "test-model-small.gguf").exists()

    async def test_a_prefix_collision_does_not_delete_another_model(self, models_app, models_client):
        """The ``{model_id}*`` prefix also matched a DIFFERENT model whose id
        begins with this one. Deleting test-model must not delete
        test-model-extra's files."""
        models_dir = models_app.state.models_dir
        own = models_dir / "test-model-small.gguf"
        other = models_dir / "test-model-extra-small.gguf"
        own.write_bytes(b"x")
        other.write_bytes(b"x")

        resp = await models_client.delete("/api/models/test-model")
        assert resp.status_code == 200
        data = resp.json()
        assert "test-model-small.gguf" in data["deleted_files"]
        assert "test-model-extra-small.gguf" not in data["deleted_files"]
        assert not own.exists(), "the model's own file is deleted"
        assert other.exists(), "the prefix-collision model's file must survive"

    async def test_no_files_answers_not_found_not_deleted(self, models_app, models_client):
        """Nothing to delete is reported as not_found, not as a successful
        deletion (the old code said "deleted" with an empty list)."""
        resp = await models_client.delete("/api/models/test-model")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "not_found"
        assert data["deleted_files"] == []