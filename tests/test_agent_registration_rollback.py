"""Tests for tsk-lfxusz immediate canonical registration and rollback on create/import.

Covers:
1. ``POST /api/agents``, JSON import, and Hermes bundle import register new
   config agents in ``agent_registry`` at birth with the right framework.
2. Registration 500 error returns a plain message without leaking exception text.
3. ``save_config_locked`` failure before disk replace rolls back both
   ``config.agents`` and the registry row across all three entry points.
4. ``save_config_locked`` failure *after* disk replace keeps both the config
   entry and the registry row and continues as success.
5. Hermes background deploy failure (``success=False`` or pre-provision
   exception) deletes the registry row after saving the removal, and keeps
   both if the cleanup save fails.
"""

from __future__ import annotations

import asyncio
import io
import tarfile
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi import FastAPI, UploadFile
from httpx import ASGITransport, AsyncClient

from tinyagentos import agent_registration
from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.config import load_config, save_config_locked
from tinyagentos.routes import agent_import, agents as agents_route


@pytest_asyncio.fixture
async def registry(tmp_path):
    store = AgentRegistryStore(tmp_path / "registry.db")
    await store.init()
    try:
        yield store
    finally:
        await store.close()


def _auth_mgr(owner_id: str = "owner-1"):
    return SimpleNamespace(
        get_primary_user=lambda: {"id": owner_id},
        get_user_by_id=lambda _uid: None,
    )


def _make_real_config(tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("agents: []\n", encoding="utf-8")
    return load_config(cfg_path)


def _make_app(config, registry):
    app = FastAPI()
    app.include_router(agents_route.router)
    app.state.config = config
    app.state.agent_registry = registry
    app.state.auth = _auth_mgr("owner-1")
    app.state.channels = SimpleNamespace(add=AsyncMock())
    app.state.relationships = SimpleNamespace(list_groups=AsyncMock(return_value=[]), add_member=AsyncMock())
    app.dependency_overrides[agents_route.require_admin] = lambda: None

    @app.middleware("http")
    async def _attach_user(request, call_next):
        request.state.user_id = "admin-1"
        request.state.is_admin = True
        return await call_next(request)

    return app


def _make_hermes_upload() -> UploadFile:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("SOUL.md")
        data = b"# Soul\n"
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    buf.seek(0)
    return UploadFile(file=buf, filename="profile.tar.gz")


@pytest.mark.asyncio
async def test_add_agent_and_json_import_register_canonical_id_and_framework(registry, tmp_path):
    config = _make_real_config(tmp_path)
    app = _make_app(config, registry)

    with patch.object(agents_route, "save_config_locked", new=AsyncMock()):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.post(
                "/api/agents",
                json={"name": "Alpha Bot", "host": "h1", "qmd_index": "alpha"},
            )
            assert r1.status_code == 200, r1.text
            assert len(config.agents) == 1
            cid1 = config.agents[0].get("registry_canonical_id")
            assert cid1
            reg1 = await registry.get(cid1)
            assert reg1 is not None and reg1["user_id"] == "admin-1"
            assert reg1["framework"] == "none"

            r2 = await client.post(
                "/api/agents/import",
                json={
                    "version": 1,
                    "agent": {"name": "Beta Bot", "host": "h2", "qmd_index": "beta"},
                    "channels": [],
                    "groups": [],
                },
            )
            assert r2.status_code == 200, r2.text
            assert len(config.agents) == 2
            cid2 = config.agents[1].get("registry_canonical_id")
            assert cid2 and cid2 != cid1
            reg2 = await registry.get(cid2)
            assert reg2 is not None and reg2["user_id"] == "admin-1"
            assert reg2["framework"] == "none"


@pytest.mark.asyncio
async def test_register_500_does_not_leak_exception_text(registry, tmp_path):
    config = _make_real_config(tmp_path)
    app = _make_app(config, registry)

    with patch.object(registry, "register", new=AsyncMock(side_effect=RuntimeError("secret-internal-dsn"))):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.post(
                "/api/agents",
                json={"name": "Leak Check", "host": "h1", "qmd_index": "leak"},
            )
            assert r.status_code == 500
            assert "secret-internal-dsn" not in r.text
            assert config.agents == []


@pytest.mark.asyncio
async def test_add_agent_save_failure_rolls_back_registry_and_config(registry, tmp_path):
    config = _make_real_config(tmp_path)
    app = _make_app(config, registry)

    with patch.object(agents_route, "save_config_locked", new=AsyncMock(side_effect=OSError("disk full"))):
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as client:
            r = await client.post(
                "/api/agents",
                json={"name": "Rollback Add", "host": "h1", "qmd_index": "rb"},
            )
            assert r.status_code == 500

    assert config.agents == []
    assert await registry.list_all() == []


@pytest.mark.asyncio
async def test_json_import_save_failure_rolls_back_registry_and_config(registry, tmp_path):
    config = _make_real_config(tmp_path)
    app = _make_app(config, registry)

    with patch.object(agents_route, "save_config_locked", new=AsyncMock(side_effect=OSError("disk full"))):
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as client:
            r = await client.post(
                "/api/agents/import",
                json={
                    "version": 1,
                    "agent": {"name": "Rollback JSON", "host": "h2", "qmd_index": "rb"},
                    "channels": [],
                    "groups": [],
                },
            )
            assert r.status_code == 500

    assert config.agents == []
    assert await registry.list_all() == []


@pytest.mark.asyncio
async def test_hermes_bundle_import_registers_canonical_id_and_rolls_back_on_save_error(registry, tmp_path):
    config = _make_real_config(tmp_path)
    req = SimpleNamespace(
        state=SimpleNamespace(user_id="admin-1", is_admin=True),
        app=SimpleNamespace(
            state=SimpleNamespace(
                config=config,
                agent_registry=registry,
                auth=_auth_mgr("owner-1"),
                deploy_tasks={},
                data_dir=tmp_path,
                llm_proxy=None,
                secrets=None,
            )
        ),
    )

    with (
        patch.object(agent_import, "save_config_locked", new=AsyncMock()),
        patch("taosmd.agents.register_agent", return_value=None),
        patch("asyncio.create_task", side_effect=lambda coro: (coro.close(), None)[1]),
    ):
        resp = await agent_import.import_hermes_agent(
            req, framework="hermes", bundle=_make_hermes_upload(),
            name="Hermes Helper", model=None, secrets=None,
        )

    assert resp.status_code == 202, resp.body
    assert len(config.agents) == 1
    cid = config.agents[0].get("registry_canonical_id")
    assert cid
    reg = await registry.get(cid)
    assert reg is not None
    assert reg["user_id"] == "admin-1"
    assert reg["framework"] == "hermes"

    with (
        patch.object(agent_import, "save_config_locked", new=AsyncMock(side_effect=OSError("disk full"))),
        patch("taosmd.agents.register_agent", return_value=None),
        pytest.raises(OSError, match="disk full"),
    ):
        await agent_import.import_hermes_agent(
            req, framework="hermes", bundle=_make_hermes_upload(),
            name="Hermes Rollback", model=None, secrets=None,
        )

    assert len(config.agents) == 1
    assert [r["canonical_id"] for r in await registry.list_all()] == [cid]


@pytest.mark.asyncio
async def test_hermes_background_deploy_failure_deletes_registry_row_and_save_error_keeps_both(registry, tmp_path):
    """Background deploy returning success=False or raising deletes the registry row
    after saving the removal; if that save fails, both entry and registry row stay."""

    async def _run_import(name: str, deploy_mock, fail_cleanup_save: bool = False):
        sub = tmp_path / name.replace(" ", "_")
        sub.mkdir(exist_ok=True)
        config = _make_real_config(sub)
        tasks: list = []
        req = SimpleNamespace(
            state=SimpleNamespace(user_id="admin-1", is_admin=True),
            app=SimpleNamespace(
                state=SimpleNamespace(
                    config=config,
                    agent_registry=registry,
                    auth=_auth_mgr("owner-1"),
                    deploy_tasks={},
                    data_dir=sub,
                    llm_proxy=None,
                    secrets=None,
                    registry=None,
                )
            ),
        )
        save_calls = {"n": 0}

        async def _save(cfg, path):
            save_calls["n"] += 1
            if fail_cleanup_save and save_calls["n"] == 2:
                raise OSError("cleanup save failed")
            await save_config_locked(cfg, path)

        with (
            patch.object(agent_import, "save_config_locked", side_effect=_save),
            patch.object(agent_import, "_notify_failure", new=AsyncMock()),
            patch("taosmd.agents.register_agent", return_value=None),
            patch("tinyagentos.deployer.deploy_agent", new=deploy_mock),
            patch("asyncio.create_task", side_effect=lambda coro: tasks.append(coro)),
        ):
            resp = await agent_import.import_hermes_agent(
                req, framework="hermes", bundle=_make_hermes_upload(),
                name=name, model=None, secrets=None,
            )
            assert resp.status_code == 202
            assert len(tasks) == 1
            cid = config.agents[0]["registry_canonical_id"]
            await tasks[0]
        assert deploy_mock.await_count == 1
        return config, cid

    cfg_a, cid_a = await _run_import("Hermes Fail A", AsyncMock(return_value={"success": False, "error": "boom"}))
    assert cfg_a.agents == []
    assert await registry.get(cid_a) is None

    # Case B: deploy_agent raises -> keep entry (status=failed + failure_reason) and registry row together
    cfg_b, cid_b = await _run_import("Hermes Fail B", AsyncMock(side_effect=RuntimeError("boom")))
    assert len(cfg_b.agents) == 1
    assert cfg_b.agents[0]["status"] == "failed"
    assert "boom" in cfg_b.agents[0]["failure_reason"]
    assert cfg_b.agents[0]["registry_canonical_id"] == cid_b
    reg_b = await registry.get(cid_b)
    assert reg_b is not None and reg_b["canonical_id"] == cid_b

    cfg_c, cid_c = await _run_import(
        "Hermes Fail C", AsyncMock(return_value={"success": False, "error": "boom"}), fail_cleanup_save=True,
    )
    assert len(cfg_c.agents) == 1
    assert await registry.get(cid_c) is not None
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_persist_registered_agent_keeps_both_when_save_raises_after_disk_replace(registry, tmp_path):
    """If save_config_locked raises after persisting canonical_id to disk,
    keep both the config entry and the registry row and continue as success."""
    config = _make_real_config(tmp_path)
    app = _make_app(config, registry)

    async def _save_then_raise(cfg, path):
        await save_config_locked(cfg, path)
        raise OSError("post-replace sync failed")

    with patch.object(agents_route, "save_config_locked", side_effect=_save_then_raise):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.post(
                "/api/agents",
                json={"name": "Post Replace", "host": "h1", "qmd_index": "pr"},
            )
            assert r.status_code == 200, r.text

    assert len(config.agents) == 1
    cid = config.agents[0]["registry_canonical_id"]
    assert await registry.get(cid) is not None


def _plain_request(registry, auth=None, user_id="owner-1"):
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(agent_registry=registry, auth=auth)),
        state=SimpleNamespace(user_id=user_id),
    )


@pytest.mark.asyncio
async def test_failed_save_with_unreadable_config_keeps_the_identity(registry, tmp_path):
    """The file was replaced, then neither the save nor the look back succeeds:
    the entry on disk still names the id, so its registry row must stay.
    The temporary upload goes all the same."""
    config = _make_real_config(tmp_path)
    cleaned = []

    async def _save_then_raise(cfg, path):
        await save_config_locked(cfg, path)
        raise OSError("post-replace sync failed")

    with patch.object(agent_registration, "load_config", side_effect=OSError("disk gone")):
        with pytest.raises(OSError, match="post-replace sync failed"):
            await agent_registration.persist_registered_agent(
                _plain_request(registry), config, {"name": "kept", "host": "h1"}, "Kept",
                save_fn=_save_then_raise, cleanup_fn=lambda: cleaned.append(True),
            )

    assert cleaned == [True]
    on_disk = load_config(config.config_path).agents
    assert [a["name"] for a in on_disk] == ["kept"]
    assert [a["name"] for a in config.agents] == ["kept"]
    assert await registry.get(on_disk[0]["registry_canonical_id"]) is not None


@pytest.mark.asyncio
async def test_save_by_another_request_cannot_persist_an_entry_being_rolled_back(registry, tmp_path):
    """Another agent is saved while the failed one is being looked up on disk."""
    config = _make_real_config(tmp_path)
    looked, go_on = threading.Event(), threading.Event()
    real_look = agent_registration._canonical_id_on_disk

    def _slow_look(path, cid):
        found = real_look(path, cid)
        looked.set()
        assert go_on.wait(10)
        return found

    async def _save_fails(_cfg, _path):
        raise OSError("disk full")

    async def _other_request():
        assert await asyncio.to_thread(looked.wait, 10)
        config.agents.append({"name": "other", "host": "h1"})
        saving = asyncio.create_task(save_config_locked(config, config.config_path))
        await asyncio.sleep(0.2)  # the save runs here unless the lock holds it back
        go_on.set()
        await saving

    request = _plain_request(registry)
    with patch.object(agent_registration, "_canonical_id_on_disk", side_effect=_slow_look):
        failed, _ = await asyncio.gather(
            agent_registration.persist_registered_agent(
                request, config, {"name": "gone", "host": "h1"}, "Gone", save_fn=_save_fails,
            ),
            _other_request(),
            return_exceptions=True,
        )

    assert isinstance(failed, OSError)
    assert [a["name"] for a in config.agents] == ["other"]
    assert [a["name"] for a in load_config(config.config_path).agents] == ["other"]


@pytest.mark.asyncio
async def test_owner_lookup_does_not_run_on_the_event_loop(registry):
    seen = []

    def _primary():
        seen.append(threading.current_thread() is threading.main_thread())
        return {"id": "owner-1"}

    cid, err = await agent_registration.register_config_agent_for_request(
        _plain_request(registry, SimpleNamespace(get_primary_user=_primary), user_id=""), "Plain",
    )
    assert err is None
    assert (await registry.get(cid))["user_id"] == "owner-1"
    assert seen == [False]
