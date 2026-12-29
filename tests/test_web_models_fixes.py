"""Priority changes and the running-download list, through the real routes."""
import asyncio
import io
import tarfile

import pytest
import yaml
from unittest.mock import AsyncMock, patch

from tinyagentos.config import load_config
from tinyagentos.llm_gateway.resolve import routing_table
from tinyagentos.scheduler.backend_catalog import BackendCatalog, BackendEntry

from test_routes_models import catalog_with_models, models_app, models_client  # noqa: F401


async def _add(client, name, port, priority):
    resp = await client.post("/api/providers", json={
        "name": name, "type": "ollama",
        "url": f"http://{name}.invalid:{port}", "priority": priority,
    })
    assert resp.status_code == 200, resp.text


def _entry(name, priority):
    return BackendEntry(
        name=name, type="ollama", url="http://x.invalid", status="ok",
        capabilities={"llm-chat"}, models=[], priority=priority,
    )


async def _listed_priority(client, name):
    listed = (await client.get("/api/providers")).json()
    return next(p for p in listed if p["name"] == name)["priority"]


def _saved_priority(app, name):
    saved = load_config(app.state.config.config_path)
    return next(b for b in saved.backends if b["name"] == name)["priority"]


@pytest.mark.asyncio
class TestProviderPriority:
    async def test_patch_priority_is_listed_and_saved(self, client, app):
        await _add(client, "first", 30001, 10)
        resp = await client.patch("/api/providers/first", json={"priority": 5})
        assert resp.status_code == 200
        assert await _listed_priority(client, "first") == 5
        assert _saved_priority(app, "first") == 5

    async def test_patch_priority_reorders_without_restart(self, client, app):
        await _add(client, "first", 30001, 10)
        await _add(client, "second", 30002, 20)
        fallback = app.state.fallback
        # What the controller holds after a start-up with these two configured.
        fallback.backends = sorted(app.state.config.backends, key=lambda b: b["priority"])
        # The test client runs no start-up, which is where the catalog is made.
        # A save asks every service at once, so the probe has to answer like one.
        answer = {"status": "ok", "models": [{"name": "m1", "id": "m1"}]}
        catalog = BackendCatalog(app.state.config.backends, probe_fn=AsyncMock(return_value=answer))
        app.state.backend_catalog = catalog
        catalog._entries = {"first": _entry("first", 10), "second": _entry("second", 20)}

        resp = await client.patch("/api/providers/second", json={"priority": 1})
        assert resp.status_code == 200

        names = [b["name"] for b in fallback.backends if b["name"] in ("first", "second")]
        assert names == ["second", "first"]
        await asyncio.wait_for(asyncio.gather(*app.state._background_tasks), 10)
        ordered = [e.name for e in catalog.backends_with_capability("llm-chat")
                   if e.name in ("first", "second")]
        assert ordered == ["second", "first"]
        table = await routing_table(app.state)
        urls = [e["litellm_params"].get("api_base", "") for e in table]
        hosts = [u for u in urls if "first.invalid" in u or "second.invalid" in u]
        assert "second.invalid" in hosts[0]

    @pytest.mark.parametrize("bad", [0, 1000, -1, 5.5, "5", True])
    async def test_patch_priority_out_of_range_is_refused(self, client, app, bad):
        await _add(client, "first", 30001, 10)
        resp = await client.patch("/api/providers/first", json={"priority": bad})
        assert resp.status_code == 422
        assert _saved_priority(app, "first") == 10


async def _replace_by_saving(client, app):
    text = (await client.get("/api/config")).json()["yaml"]
    resp = await client.put("/api/config", json={"yaml": text})
    assert resp.status_code == 200, resp.text


async def _replace_by_restoring(client, app):
    data = app.state.config_path.read_bytes()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        member = tarfile.TarInfo("backup/config.yaml")
        member.size = len(data)
        tar.addfile(member, io.BytesIO(data))
    resp = await client.post("/api/restore", files={"file": ("b.tar.gz", buf.getvalue())})
    assert resp.status_code == 200, resp.text


async def _started_with_two(client, app):
    """Two providers, with the fallback and catalog holding them as after a start-up."""
    await _add(client, "first", 30001, 10)
    await _add(client, "second", 30002, 20)
    app.state.fallback.backends = sorted(app.state.config.backends, key=lambda b: b["priority"])
    catalog = BackendCatalog(
        app.state.config.backends, probe_fn=AsyncMock(return_value={"status": "ok", "models": []})
    )
    app.state.backend_catalog = catalog
    await catalog.refresh()
    return catalog


def _order(app, catalog):
    ours = ("first", "second")
    fallback = [b["name"] for b in app.state.fallback.backends if b["name"] in ours]
    listed = [e.name for e in catalog.backends_with_capability("llm-chat") if e.name in ours]
    return fallback, listed


@pytest.mark.asyncio
class TestConfigReplaced:
    @pytest.mark.parametrize("replace", [_replace_by_saving, _replace_by_restoring])
    async def test_priority_still_reorders_after_the_config_is_replaced(self, client, app, replace):
        catalog = await _started_with_two(client, app)
        before = app.state.config
        await replace(client, app)
        assert app.state.config is not before

        resp = await client.patch("/api/providers/second", json={"priority": 1})
        assert resp.status_code == 200
        # The next probe reads the priority again: it must not bring the old one back.
        await catalog.refresh()

        assert _order(app, catalog) == (["second", "first"], ["second", "first"])

    async def test_a_saved_config_reaches_fallback_and_catalog_at_once(self, client, app):
        catalog = await _started_with_two(client, app)
        data = yaml.safe_load((await client.get("/api/config")).json()["yaml"])
        data["backends"] = [b for b in data["backends"] if b["name"] != "first"]
        resp = await client.put("/api/config", json={"yaml": yaml.safe_dump(data)})
        assert resp.status_code == 200, resp.text

        assert _order(app, catalog) == (["second"], ["second"])

    async def test_a_probe_under_way_does_not_bring_a_removed_backend_back(self, client, app):
        catalog = await _started_with_two(client, app)
        release, probing = asyncio.Event(), asyncio.Event()

        async def _slow_probe(_backend):
            probing.set()
            await release.wait()
            return {"status": "ok", "models": []}

        catalog._probe_fn = _slow_probe
        probe = asyncio.create_task(catalog.refresh())
        await probing.wait()
        data = yaml.safe_load((await client.get("/api/config")).json()["yaml"])
        data["backends"] = [b for b in data["backends"] if b["name"] != "first"]
        before = app.state.config
        save = asyncio.create_task(client.put("/api/config", json={"yaml": yaml.safe_dump(data)}))
        # The probe is let go only after the save has taken effect.
        while app.state.config is before:
            await asyncio.sleep(0.01)
        release.set()
        await probe
        assert (await save).status_code == 200

        assert "first" not in [e.name for e in catalog.backends()]


@pytest.mark.asyncio
async def test_running_download_names_the_model_it_is_for(models_app, models_client):  # noqa: F811
    async def _still_running(*_a, **_k):
        await asyncio.sleep(30)

    dm = models_app.state.download_manager
    with patch.object(dm, "_download_with_fallback", new=AsyncMock(side_effect=_still_running)):
        started = await models_client.post(
            "/api/models/download", json={"app_id": "test-model", "variant_id": "small"},
        )
        assert started.status_code == 200
        listed = (await models_client.get("/api/models/downloads")).json()["downloads"]
    running = dm._running["test-model-small"]
    running.cancel()
    row = next(d for d in listed if d["id"] == "test-model-small")
    assert row["download_id"] == "test-model-small"
    assert row["app_id"] == "test-model"


@pytest.mark.asyncio
async def test_installer_download_names_the_model_it_is_for(models_app, models_client):  # noqa: F811
    with patch(
        "tinyagentos.installers.hf_multi_installer.HFMultiInstaller.install",
        new=AsyncMock(return_value={"success": True}),
    ):
        await models_client.post(
            "/api/models/download", json={"app_id": "test-model", "variant_id": "multi"},
        )
        await models_app.state.download_manager._running["test-model-multi"]
    row = (await models_client.get("/api/models/downloads/test-model-multi")).json()
    assert row["app_id"] == "test-model"
