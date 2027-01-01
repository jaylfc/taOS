"""Tests for tsk-lfxusz: keep config-only agent IDs stable across restarts.

Covers:
1. Existing-DB startup migration: ``run_agent_owner_startup`` assigns
   canonical ids, saves config, and only then rekeys ``agent_view`` and
   ``agent_view_agent_label`` rows (shown_name, colour, group_id, position,
   hidden, labels) for all users; second startup is an idempotent no-op.
2. Startup failure safety:
   (a) ``rekey_agent`` raises on first start -> second start repairs it.
   (b) ``save_fn`` raises -> views stay untouched under ``config:<id>``.
3. Conflict-safe ``AgentViewStore.rekey_agent`` when the target id already has
   a view row or overlapping label for a user.
4. Newly created (``POST /api/agents``) and imported (JSON and Hermes bundle)
   config agents are registered in ``agent_registry`` immediately with their
   framework (``agent.get("framework") or "none"``), do not leak exception
   details on 500, and roll back both ``config.agents`` and the registry row
   if ``save_config_locked`` fails.
"""

from __future__ import annotations

import io
import tarfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi import FastAPI, UploadFile
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.agent_view_store import AgentViewStore
from tinyagentos.config import load_config, save_config_locked
from tinyagentos.migrations.agent_owner import run_agent_owner_startup
from tinyagentos.routes import agent_import, agents as agents_route


@pytest_asyncio.fixture
async def stores(tmp_path):
    registry = AgentRegistryStore(tmp_path / "registry.db")
    view = AgentViewStore(tmp_path / "agent_view.db")
    await registry.init()
    await view.init()
    try:
        yield registry, view
    finally:
        await view.close()
        await registry.close()


def _auth_mgr(owner_id: str = "user-owner"):
    return SimpleNamespace(get_primary_user=lambda: {"id": owner_id})


def _make_config(tmp_path, agents: list[dict]):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("agents: []\n", encoding="utf-8")
    return SimpleNamespace(agents=agents, archived_agents=[], config_path=cfg_path)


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
async def test_startup_rekeys_existing_view_and_labels_after_save(stores, tmp_path):
    registry, view = stores
    config = _make_config(tmp_path, [{"name": "helper", "display_name": "Helper", "host": "h1"}])
    save_fn = AsyncMock()

    await view.create_group_with_members("user-a", "Work", "blue", [])
    grp_a_id = (await view.list_groups("user-a"))[0]["id"]
    lbl_1_id, _ = await view.create_label_and_bump("user-a", "urgent", "red")
    lbl_2_id, _ = await view.create_label_and_bump("user-a", "ops", "green")
    await view.patch_agent(
        "user-a",
        "config:helper",
        {"shown_name": "My Helper", "colour": "teal", "group_id": grp_a_id, "position": 3, "hidden": 0},
        [lbl_1_id, lbl_2_id],
    )
    await view.patch_agent(
        "user-b",
        "config:helper",
        {"shown_name": "Hidden Helper", "colour": "purple", "hidden": 1},
        None,
    )
    rev_a_before = await view.revision("user-a")
    rev_b_before = await view.revision("user-b")

    assigned = await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, save_fn)
    assert assigned == ["helper"]
    assert save_fn.await_count == 1

    cid = config.agents[0].get("registry_canonical_id")
    assert cid and not cid.startswith("config:")
    reg_row = await registry.get(cid)
    assert reg_row is not None and reg_row["user_id"] == "user-a"

    snap_a = await view.snapshot("user-a", [cid, "config:helper"])
    assert snap_a["revision"] == rev_a_before + 1
    assert [r["agent_id"] for r in snap_a["rows"]] == [cid]
    row_a = snap_a["rows"][0]
    assert row_a["shown_name"] == "My Helper"
    assert row_a["colour"] == "teal"
    assert row_a["group_id"] == grp_a_id
    assert row_a["position"] == 3
    assert row_a["hidden"] is False
    assert sorted(snap_a["agent_labels"][cid]) == sorted([lbl_1_id, lbl_2_id])
    assert snap_a["agent_labels"]["config:helper"] == []

    snap_b = await view.snapshot("user-b", [cid, "config:helper"])
    assert snap_b["revision"] == rev_b_before + 1
    assert [r["agent_id"] for r in snap_b["rows"]] == [cid]
    assert snap_b["rows"][0]["shown_name"] == "Hidden Helper"
    assert snap_b["rows"][0]["colour"] == "purple"
    assert snap_b["rows"][0]["hidden"] is True

    # Second startup: idempotent no-op.
    assigned_again = await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, save_fn)
    assert assigned_again == []
    assert save_fn.await_count == 1
    assert config.agents[0]["registry_canonical_id"] == cid
    assert await view.revision("user-a") == rev_a_before + 1
    assert await view.revision("user-b") == rev_b_before + 1


@pytest.mark.asyncio
async def test_startup_rekey_failure_repairs_on_second_start(stores, tmp_path):
    registry, view = stores
    config = _make_config(tmp_path, [{"name": "helper", "display_name": "Helper", "host": "h1"}])
    save_fn = AsyncMock()
    await view.patch_agent("user-a", "config:helper", {"shown_name": "Saved Name", "colour": "green"}, None)

    # First start: save succeeds, but rekey_agent raises.
    with patch.object(view, "rekey_agent", new=AsyncMock(side_effect=RuntimeError("db busy"))):
        assigned = await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, save_fn)
    assert assigned == ["helper"]
    cid = config.agents[0]["registry_canonical_id"]
    assert cid
    snap_mid = await view.snapshot("user-a", [cid, "config:helper"])
    assert [r["agent_id"] for r in snap_mid["rows"]] == ["config:helper"]

    # Second start: agent already has cid, rekey_config_agent_views still runs and repairs it.
    assigned_2 = await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, save_fn)
    assert assigned_2 == []
    snap_after = await view.snapshot("user-a", [cid, "config:helper"])
    assert [r["agent_id"] for r in snap_after["rows"]] == [cid]
    assert snap_after["rows"][0]["shown_name"] == "Saved Name"
    assert snap_after["rows"][0]["colour"] == "green"


@pytest.mark.asyncio
async def test_startup_save_failure_leaves_views_under_old_key(stores, tmp_path):
    registry, view = stores
    config = _make_config(tmp_path, [{"name": "helper", "display_name": "Helper", "host": "h1"}])
    await view.patch_agent("user-a", "config:helper", {"shown_name": "Keep Me", "colour": "blue"}, None)

    save_fn = AsyncMock(side_effect=OSError("disk full"))
    with pytest.raises(OSError, match="disk full"):
        await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, save_fn)

    cid = config.agents[0]["registry_canonical_id"]
    snap = await view.snapshot("user-a", [cid, "config:helper"])
    assert [r["agent_id"] for r in snap["rows"]] == ["config:helper"]
    assert snap["rows"][0]["shown_name"] == "Keep Me"


@pytest.mark.asyncio
async def test_rekey_agent_handles_existing_target_row_and_label_overlap(stores):
    _registry, view = stores
    lbl_shared_id, _ = await view.create_label_and_bump("user-a", "shared", "blue")
    lbl_old_only_id, _ = await view.create_label_and_bump("user-a", "legacy", "grey")

    await view.patch_agent("user-a", "config:dup", {"shown_name": "Old", "colour": "red"}, [lbl_shared_id, lbl_old_only_id])
    await view.patch_agent("user-a", "dup-canon-1", {"shown_name": "New", "colour": "green"}, [lbl_shared_id])

    moved = await view.rekey_agent("config:dup", "dup-canon-1")
    assert moved == 1

    snap = await view.snapshot("user-a", ["config:dup", "dup-canon-1"])
    assert [r["agent_id"] for r in snap["rows"]] == ["dup-canon-1"]
    assert snap["rows"][0]["shown_name"] == "New"
    assert snap["rows"][0]["colour"] == "green"
    assert sorted(snap["agent_labels"]["dup-canon-1"]) == sorted([lbl_shared_id, lbl_old_only_id])
    assert snap["agent_labels"]["config:dup"] == []


@pytest.mark.asyncio
async def test_add_agent_and_json_import_register_canonical_id_and_framework(stores, tmp_path):
    registry, _view = stores
    config = _make_config(tmp_path, [])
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
                    "agent": {"name": "Beta Bot", "host": "h2", "qmd_index": "beta", "framework": "claude-code"},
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
async def test_register_500_does_not_leak_exception_text(stores, tmp_path):
    registry, _view = stores
    config = _make_config(tmp_path, [])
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
async def test_add_agent_save_failure_rolls_back_registry_and_config(stores, tmp_path):
    registry, _view = stores
    config = _make_config(tmp_path, [])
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
async def test_json_import_save_failure_rolls_back_registry_and_config(stores, tmp_path):
    registry, _view = stores
    config = _make_config(tmp_path, [])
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
async def test_hermes_bundle_import_registers_canonical_id_and_rolls_back_on_save_error(stores, tmp_path):
    registry, _view = stores
    config = _make_config(tmp_path, [])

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

    # Happy path
    with (
        patch.object(agent_import, "save_config_locked", new=AsyncMock()),
        patch("taosmd.agents.register_agent", return_value=None),
        patch("asyncio.create_task", side_effect=lambda coro: (coro.close(), None)[1]),
    ):
        resp = await agent_import.import_hermes_agent(
            req,
            framework="hermes",
            bundle=_make_hermes_upload(),
            name="Hermes Helper",
            model=None,
            secrets=None,
        )

    assert resp.status_code == 202, resp.body
    assert len(config.agents) == 1
    cid = config.agents[0].get("registry_canonical_id")
    assert cid
    reg = await registry.get(cid)
    assert reg is not None
    assert reg["user_id"] == "admin-1"
    assert reg["framework"] == "hermes"

    # Save failure path rolls back both config.agents and registry row
    with (
        patch.object(agent_import, "save_config_locked", new=AsyncMock(side_effect=OSError("disk full"))),
        patch("taosmd.agents.register_agent", return_value=None),
        pytest.raises(OSError, match="disk full"),
    ):
        await agent_import.import_hermes_agent(
            req,
            framework="hermes",
            bundle=_make_hermes_upload(),
            name="Hermes Rollback",
            model=None,
            secrets=None,
        )

    assert len(config.agents) == 1
    assert [r["canonical_id"] for r in await registry.list_all()] == [cid]


@pytest.mark.asyncio
async def test_load_config_without_id_rekeys_config_name_across_real_restart(stores, tmp_path):
    """Real load_config() mints a fresh UUID id for an entry written without id;
    views stored under config:<name> must still move to the canonical id and
    survive a second load_config + startup."""
    registry, view = stores
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "agents:\n  - name: helper\n    display_name: Helper\n    host: h1\n",
        encoding="utf-8",
    )
    lbl_id, _ = await view.create_label_and_bump("user-a", "pinned", "teal")
    await view.patch_agent(
        "user-a",
        "config:helper",
        {"shown_name": "Renamed Helper", "colour": "orange"},
        [lbl_id],
    )

    cfg1 = load_config(cfg_path)
    assert len(cfg1.agents) == 1
    assert cfg1.agents[0].get("id") and cfg1.agents[0]["id"] != "helper"

    assigned1 = await run_agent_owner_startup(
        cfg1, registry, _auth_mgr("user-a"), view, save_config_locked,
    )
    assert assigned1 == ["helper"]
    cid = cfg1.agents[0].get("registry_canonical_id")
    assert cid and not cid.startswith("config:")

    snap1 = await view.snapshot("user-a", [cid, "config:helper", f"config:{cfg1.agents[0]['id']}"])
    assert [r["agent_id"] for r in snap1["rows"]] == [cid]
    assert snap1["rows"][0]["shown_name"] == "Renamed Helper"
    assert snap1["rows"][0]["colour"] == "orange"
    assert snap1["agent_labels"][cid] == [lbl_id]
    assert snap1["agent_labels"]["config:helper"] == []
    rev1 = snap1["revision"]

    # Second real load_config + startup: completely unchanged.
    cfg2 = load_config(cfg_path)
    assigned2 = await run_agent_owner_startup(
        cfg2, registry, _auth_mgr("user-a"), view, save_config_locked,
    )
    assert assigned2 == []
    assert cfg2.agents[0]["registry_canonical_id"] == cid
    snap2 = await view.snapshot("user-a", [cid, "config:helper"])
    assert snap2["revision"] == rev1
    assert [r["agent_id"] for r in snap2["rows"]] == [cid]
    assert snap2["rows"][0]["shown_name"] == "Renamed Helper"
    assert snap2["agent_labels"][cid] == [lbl_id]
