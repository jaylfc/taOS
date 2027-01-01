"""Tests for tsk-lfxusz startup view rekeying across restarts.

Covers:
1. Existing-DB startup migration: ``run_agent_owner_startup`` assigns
   canonical ids, saves config, and only then rekeys ``agent_view`` and
   ``agent_view_agent_label`` rows for all users; second startup is a no-op.
2. Startup failure safety:
   (a) ``rekey_agent`` raises on first start -> second start repairs it.
   (b) ``save_fn`` raises -> views stay untouched under ``config:<id>``.
3. Real ``load_config`` + ``save_config_locked`` restart when config.yaml had
   no ``id`` (``normalize_agent`` mints a UUID, ``config:<name>`` still moves).
4. Name-vs-id precedence: ``config:<name>`` never steals another agent's id.
5. Replaced dangling canonical ids persist in ``view_rekey_from`` across
   restarts until rekey succeeds, and are stripped from ``_public_agent``.
6. Conflict-safe ``AgentViewStore.rekey_agent`` when the target id already has
   a view row or overlapping label for a user.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.agent_view_store import AgentViewStore
from tinyagentos.config import load_config, save_config_locked
from tinyagentos.migrations.agent_owner import run_agent_owner_startup
from tinyagentos.routes import agents as agents_route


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

    with patch.object(view, "rekey_agent", new=AsyncMock(side_effect=RuntimeError("db busy"))):
        assigned = await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, save_fn)
    assert assigned == ["helper"]
    cid = config.agents[0]["registry_canonical_id"]
    assert cid
    snap_mid = await view.snapshot("user-a", [cid, "config:helper"])
    assert [r["agent_id"] for r in snap_mid["rows"]] == ["config:helper"]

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


@pytest.mark.asyncio
async def test_rekey_name_does_not_steal_another_agents_id(stores, tmp_path):
    """If agent B's name equals agent A's config id, config:<id> moves to A, never B."""
    registry, view = stores
    config = _make_config(
        tmp_path,
        [
            {"id": "other-id", "name": "shared-key", "display_name": "Agent B", "host": "h1"},
            {"id": "shared-key", "name": "agent-a", "display_name": "Agent A", "host": "h2"},
        ],
    )
    await view.patch_agent("user-a", "config:shared-key", {"shown_name": "Belongs To A", "colour": "teal"}, None)

    await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, AsyncMock())

    cid_b = config.agents[0]["registry_canonical_id"]
    cid_a = config.agents[1]["registry_canonical_id"]
    snap = await view.snapshot("user-a", [cid_a, cid_b, "config:shared-key"])
    assert [r["agent_id"] for r in snap["rows"]] == [cid_a]
    assert snap["rows"][0]["shown_name"] == "Belongs To A"


@pytest.mark.asyncio
async def test_replaced_dangling_id_persists_in_view_rekey_from_across_two_starts(stores, tmp_path):
    """Dangling canonical id is persisted in view_rekey_from until rekey succeeds,
    and is stripped from _public_agent (API/export)."""
    registry, view = stores
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "agents:\n"
        "  - name: legacy\n"
        "    display_name: Legacy\n"
        "    host: h1\n"
        "    registry_canonical_id: dangling-old-cid\n",
        encoding="utf-8",
    )
    await view.patch_agent("user-a", "dangling-old-cid", {"shown_name": "Survives Failure", "colour": "purple"}, None)

    cfg1 = load_config(cfg_path)
    with patch.object(view, "rekey_agent", new=AsyncMock(side_effect=RuntimeError("db locked"))):
        assigned1 = await run_agent_owner_startup(cfg1, registry, _auth_mgr("user-a"), view, save_config_locked)
    assert assigned1 == ["legacy"]
    new_cid = cfg1.agents[0]["registry_canonical_id"]
    assert new_cid != "dangling-old-cid"
    assert cfg1.agents[0].get("view_rekey_from") == ["dangling-old-cid"]
    assert "view_rekey_from" not in agents_route._public_agent(cfg1.agents[0])

    cfg2 = load_config(cfg_path)
    assert cfg2.agents[0].get("view_rekey_from") == ["dangling-old-cid"]
    assigned2 = await run_agent_owner_startup(cfg2, registry, _auth_mgr("user-a"), view, save_config_locked)
    assert assigned2 == []
    assert "view_rekey_from" not in cfg2.agents[0]
    cfg3 = load_config(cfg_path)
    assert "view_rekey_from" not in cfg3.agents[0]

    snap = await view.snapshot("user-a", [new_cid, "dangling-old-cid"])
    assert [r["agent_id"] for r in snap["rows"]] == [new_cid]
    assert snap["rows"][0]["shown_name"] == "Survives Failure"


@pytest.mark.asyncio
async def test_rekey_keeps_the_label_limit_and_prefers_newer_choices(stores):
    _registry, view = stores
    ids = []
    for n in range(8):
        lid, _ = await view.create_label_and_bump("user-a", f"label-{n}", "blue")
        ids.append(lid)
    old, new = ids[:5], ids[4:8]  # four on the new id, one of them on both
    await view.patch_agent("user-a", "config:many", {}, old)
    await view.patch_agent("user-a", "many-canon", {}, new)

    await view.rekey_agent("config:many", "many-canon")

    labels = await view.agent_labels("user-a", ["config:many", "many-canon"])
    assert labels["config:many"] == []
    assert sorted(labels["many-canon"]) == sorted([*new, ids[0]])
    await view.patch_agent("user-a", "many-canon", {}, labels["many-canon"])  # still accepted


@pytest.mark.asyncio
async def test_rekey_name_does_not_take_the_view_of_an_archived_agent(stores, tmp_path):
    registry, view = stores
    config = _make_config(tmp_path, [{"id": "new-1", "name": "abc123def456", "host": "h1"}])
    config.archived_agents = [{"id": "abc123def456", "original": {"name": "old-one"}}]
    await view.patch_agent("user-a", "config:abc123def456", {"shown_name": "Old one"}, None)

    await run_agent_owner_startup(config, registry, _auth_mgr("user-a"), view, AsyncMock())

    cid = config.agents[0]["registry_canonical_id"]
    snap = await view.snapshot("user-a", [cid, "config:abc123def456"])
    assert [(r["agent_id"], r["shown_name"]) for r in snap["rows"]] == [("config:abc123def456", "Old one")]
