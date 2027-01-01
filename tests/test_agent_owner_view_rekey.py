"""Tests for tsk-lfxusz: keep config-only agent IDs stable across restarts.

Covers:
1. Existing-DB migration: a config-only agent whose per-person view row
   (shown_name, colour, group_id, position, hidden) and labels were saved
   under ``config:<id>`` keeps all of them after ``assign_ownerless_agents``
   assigns a canonical registry id, and a second startup is a no-op.
2. Conflict-safe ``AgentViewStore.rekey_agent`` when the target id already has
   a view row or overlapping label for a user.
3. Newly created (``POST /api/agents``) and imported (JSON and Hermes bundle)
   config agents are registered in ``agent_registry`` immediately and carry
   ``registry_canonical_id`` from birth.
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
from tinyagentos.migrations.agent_owner import assign_ownerless_agents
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


@pytest.mark.asyncio
async def test_assign_ownerless_rekeys_existing_view_and_labels_across_restart(stores):
    registry, view = stores
    config = SimpleNamespace(
        agents=[{"name": "helper", "display_name": "Helper", "host": "h1"}],
        archived_agents=[],
    )

    # User A and User B both customized the config-only agent before restart.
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

    assigned = await assign_ownerless_agents(config, registry, _auth_mgr("user-a"), view_store=view)
    assert assigned == ["helper"]

    cid = config.agents[0].get("registry_canonical_id")
    assert cid and not cid.startswith("config:")
    reg_row = await registry.get(cid)
    assert reg_row is not None
    assert reg_row["user_id"] == "user-a"

    # Both users' view rows and labels moved atomically to the canonical id.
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

    # Simulated second restart: idempotent no-op.
    assigned_again = await assign_ownerless_agents(config, registry, _auth_mgr("user-a"), view_store=view)
    assert assigned_again == []
    assert config.agents[0]["registry_canonical_id"] == cid
    assert await view.revision("user-a") == rev_a_before + 1
    assert await view.revision("user-b") == rev_b_before + 1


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
async def test_add_agent_and_json_import_register_canonical_id(stores, tmp_path):
    registry, _view = stores
    config = SimpleNamespace(agents=[], archived_agents=[], config_path=tmp_path / "config.yaml")

    app = FastAPI()
    app.include_router(agents_route.router)
    app.state.config = config
    app.state.agent_registry = registry
    app.state.auth = _auth_mgr("owner-1")
    app.state.channels = SimpleNamespace(add=AsyncMock())
    app.state.relationships = SimpleNamespace(list_groups=AsyncMock(return_value=[]), add_member=AsyncMock())

    # Bypass admin auth dependency for focused route test; set request.state.user_id.
    app.dependency_overrides[agents_route.require_admin] = lambda: None

    @app.middleware("http")
    async def _attach_user(request, call_next):
        request.state.user_id = "admin-1"
        request.state.is_admin = True
        return await call_next(request)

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


@pytest.mark.asyncio
async def test_hermes_bundle_import_registers_canonical_id(stores, tmp_path):
    registry, _view = stores
    config = SimpleNamespace(agents=[], archived_agents=[], config_path=tmp_path / "config.yaml")

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("SOUL.md")
        data = b"# Soul\n"
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    buf.seek(0)
    upload = UploadFile(file=buf, filename="profile.tar.gz")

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
            req,
            framework="hermes",
            bundle=upload,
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
