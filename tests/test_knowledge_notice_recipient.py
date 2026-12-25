"""Notice about a knowledge item goes only to the person it belongs to.

Tests the _notify logic: item user_id determines the recipient, and only
subscriptions whose agent owner matches that recipient receive the notice.
"""
from __future__ import annotations

import pytest

from unittest.mock import AsyncMock

from types import SimpleNamespace

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.knowledge_ingest import IngestPipeline
from tinyagentos.knowledge_store import KnowledgeStore
from tinyagentos.notifications import NotificationStore


ADMIN = {"id": "admin-1", "is_admin": True}
MEMBER = {"id": "member-1", "is_admin": False}


def _auth(*users):
    return SimpleNamespace(list_users=lambda: list(users))


async def _registry(tmp_path):
    registry = AgentRegistryStore(tmp_path / "agent_registry.db")
    await registry.init()
    return registry


async def _register(registry, name, owner):
    rec = await registry.register(
        framework="claude-code", display_name=name, user_id=owner, origin="taos-deployed",
    )
    return rec["canonical_id"]


@pytest.mark.asyncio
async def test_item_of_A_no_subscriptions_one_notice_for_A(tmp_path):
    """an item of member A, no subscriptions: one notice, for A. It fails on the code of today."""
    registry = await _registry(tmp_path)
    await _register(registry, "my-agent", "member-1")
    store = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await store.init()
    notif_store = NotificationStore(tmp_path / "notifications.db")
    await notif_store.init()
    try:
        # No subscriptions needed for this test - the general notice should go to A
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com", title="A story",
            author="", content="", summary="", categories=["Tech"], tags=[],
            metadata={}, status="ready", monitor={}, user_id="member-1",
        )
        pipeline = IngestPipeline(
            store=store,
            http_client=AsyncMock(),
            fetch_client=AsyncMock(),
            notifications=notif_store,
            category_engine=AsyncMock(),
            qmd_base_url="",
            llm_base_url="",
            registry=registry,
            auth=_auth(ADMIN, MEMBER),
        )
        await pipeline._notify(item_id, "A story", ["Tech"])
        rows = await notif_store.list(limit=100)
        hits = [r for r in rows if r.get("title") == "New knowledge item: A story"]
        assert len(hits) == 1, f"Expected 1 notice for A, got {hits}"
        assert hits[0]["user_id"] == "member-1", (
            f"Expected notice for member-1, got user_id={hits[0]['user_id']}"
        )
    finally:
        await notif_store.close()
        await store.close()


@pytest.mark.asyncio
async def test_item_of_A_subscribed_by_agent_of_A_and_B_one_notice_for_A(tmp_path):
    """an item of A, subscribed by an agent of A and by an agent of B: one notice that names the agent of A, for A; none for B. It fails on the code of today."""
    registry = await _registry(tmp_path)
    cid_a = await _register(registry, "agent-A", "member-1")
    cid_b = await _register(registry, "agent-B", "admin-1")
    store = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await store.init()
    notif_store = NotificationStore(tmp_path / "notifications.db")
    await notif_store.init()
    try:
        # Subscribe both agents to Tech category
        await store.set_subscription("agent-A", "Tech", False)
        await store.set_subscription("agent-B", "Tech", False)
        config = SimpleNamespace(agents=[
            {"name": "agent-A", "registry_canonical_id": cid_a},
            {"name": "agent-B", "registry_canonical_id": cid_b},
        ])
        pipeline = IngestPipeline(
            store=store,
            http_client=AsyncMock(),
            fetch_client=AsyncMock(),
            notifications=notif_store,
            category_engine=AsyncMock(),
            qmd_base_url="",
            llm_base_url="",
            registry=registry,
            auth=_auth(ADMIN, MEMBER),
            config=config,
        )
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com", title="A story",
            author="", content="", summary="", categories=["Tech"], tags=[],
            metadata={}, status="ready", monitor={}, user_id="member-1",
        )
        await pipeline._notify(item_id, "A story", ["Tech"])
        rows = await notif_store.list(limit=100)
        # Should have one notice naming agent-A, for member-1
        agent_notices = [r for r in rows if "agent-A" in (r.get("title") or "")]
        assert len(agent_notices) == 1, f"Expected 1 notice for agent-A, got {rows}"
        assert agent_notices[0]["user_id"] == "member-1", (
            f"Expected member-1, got {agent_notices[0]['user_id']}"
        )
        # No notice for agent-B (admin-1 should not get it)
        admin_notices = [r for r in rows if "agent-B" in (r.get("title") or "")]
        assert len(admin_notices) == 0, f"Expected no notice for agent-B, got {admin_notices}"
    finally:
        await notif_store.close()
        await store.close()


@pytest.mark.asyncio
async def test_item_of_A_subscribed_only_by_agent_of_B_general_notice_for_A(tmp_path):
    """an item of A, subscribed only by an agent of B: the general notice, for A."""
    registry = await _registry(tmp_path)
    cid_b = await _register(registry, "agent-B", "admin-1")
    store = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await store.init()
    notif_store = NotificationStore(tmp_path / "notifications.db")
    await notif_store.init()
    try:
        # Subscribe only agent-B to Tech category
        await store.set_subscription("agent-B", "Tech", False)
        pipeline = IngestPipeline(
            store=store,
            http_client=AsyncMock(),
            fetch_client=AsyncMock(),
            notifications=notif_store,
            category_engine=AsyncMock(),
            qmd_base_url="",
            llm_base_url="",
            registry=registry,
            auth=_auth(ADMIN, MEMBER),
            config=SimpleNamespace(agents=[{"name": "agent-B", "registry_canonical_id": cid_b}]),
        )
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com", title="A story",
            author="", content="", summary="", categories=["Tech"], tags=[],
            metadata={}, status="ready", monitor={}, user_id="member-1",
        )
        await pipeline._notify(item_id, "A story", ["Tech"])
        rows = await notif_store.list(limit=100)
        # Should have the general notice for member-1 (the item's person)
        # recipient = existing_person_or_admin("member-1", auth) = "member-1"
        # agent-B's owner = admin-1 != member-1, so filtered out
        # No subscriptions left → general notice to recipient = member-1
        general_notices = [r for r in rows if r.get("title") == "New knowledge item: A story"]
        assert len(general_notices) == 1, f"Expected 1 general notice, got {general_notices}"
        assert general_notices[0]["user_id"] == "member-1", (
            f"Expected member-1, got {general_notices[0]['user_id']}"
        )
        assert len(rows) == 1, f"Expected no other notice, got {rows}"
    finally:
        await notif_store.close()
        await store.close()


@pytest.mark.asyncio
async def test_item_without_a_person_first_admin(tmp_path):
    """an item without a person: the first admin."""
    registry = await _registry(tmp_path)
    store = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await store.init()
    notif_store = NotificationStore(tmp_path / "notifications.db")
    await notif_store.init()
    try:
        pipeline = IngestPipeline(
            store=store,
            http_client=AsyncMock(),
            fetch_client=AsyncMock(),
            notifications=notif_store,
            category_engine=AsyncMock(),
            qmd_base_url="",
            llm_base_url="",
            registry=registry,
            auth=_auth(ADMIN, MEMBER),
        )
        # Create an item WITHOUT a user_id
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com", title="A story",
            author="", content="", summary="", categories=["Tech"], tags=[],
            metadata={}, status="ready", monitor={}, user_id="",
        )
        await pipeline._notify(item_id, "A story", ["Tech"])
        rows = await notif_store.list(limit=100)
        # recipient = existing_person_or_admin(None, auth) = first admin = "admin-1"
        admin_notices = [r for r in rows if r.get("user_id") == "admin-1"]
        assert len(admin_notices) == 1, f"Expected 1 admin notice, got {admin_notices}"
    finally:
        await notif_store.close()
        await store.close()


@pytest.mark.asyncio
async def test_an_agent_with_two_matching_categories_gives_one_notice(tmp_path):
    registry = await _registry(tmp_path)
    cid = await _register(registry, "agent-A", "member-1")
    store = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await store.init()
    notif_store = NotificationStore(tmp_path / "notifications.db")
    await notif_store.init()
    try:
        await store.set_subscription("agent-A", "Tech", False)
        await store.set_subscription("agent-A", "News", True)
        pipeline = IngestPipeline(
            store=store, http_client=AsyncMock(), fetch_client=AsyncMock(), notifications=notif_store,
            category_engine=AsyncMock(), qmd_base_url="", llm_base_url="", registry=registry,
            auth=_auth(ADMIN, MEMBER),
            config=SimpleNamespace(agents=[{"name": "agent-A", "registry_canonical_id": cid}]),
        )
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com", title="A story",
            author="", content="", summary="", categories=["Tech", "News"], tags=[],
            metadata={}, status="ready", monitor={}, user_id="member-1",
        )
        await pipeline._notify(item_id, "A story", ["Tech", "News"])
        rows = await notif_store.list(limit=100)
        assert [r["title"] for r in rows] == ["New knowledge item for agent-A: A story"]
        assert "'Tech'" in rows[0]["message"] and "'News'" in rows[0]["message"]
        assert "auto_ingest=True" in rows[0]["message"]
    finally:
        await notif_store.close()
        await store.close()


async def _pipeline(tmp_path, registry, config=None):
    store = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await store.init()
    notif_store = NotificationStore(tmp_path / "notifications.db")
    await notif_store.init()
    pipeline = IngestPipeline(
        store=store, http_client=AsyncMock(), fetch_client=AsyncMock(), notifications=notif_store,
        category_engine=AsyncMock(), qmd_base_url="", llm_base_url="", registry=registry,
        auth=_auth(ADMIN, MEMBER), config=config,
    )
    return store, notif_store, pipeline


@pytest.mark.asyncio
async def test_a_deleted_item_gives_no_notice(tmp_path):
    store, notif_store, pipeline = await _pipeline(tmp_path, await _registry(tmp_path))
    try:
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com", title="A story",
            author="", content="", summary="", categories=["Tech"], tags=[],
            metadata={}, status="ready", monitor={}, user_id="member-1",
        )
        assert await store.delete_item(item_id)
        await pipeline._notify(item_id, "A story", ["Tech"])
        assert await notif_store.list(limit=100) == []
    finally:
        await notif_store.close()
        await store.close()


@pytest.mark.asyncio
async def test_spaces_around_an_agent_name_do_not_give_a_second_notice(tmp_path):
    registry = await _registry(tmp_path)
    cid = await _register(registry, "agent-A", "member-1")
    config = SimpleNamespace(agents=[{"name": "agent-A", "registry_canonical_id": cid}])
    store, notif_store, pipeline = await _pipeline(tmp_path, registry, config)
    try:
        await store.set_subscription("agent-A", "Tech", False)
        await store.set_subscription(" agent-A ", "Tech", False)
        item_id = await store.add_item(
            source_type="article", source_url="https://example.com", title="A story",
            author="", content="", summary="", categories=["Tech"], tags=[],
            metadata={}, status="ready", monitor={}, user_id="member-1",
        )
        await pipeline._notify(item_id, "A story", ["Tech"])
        rows = await notif_store.list(limit=100)
        assert [r["title"] for r in rows] == ["New knowledge item for agent-A: A story"]
    finally:
        await notif_store.close()
        await store.close()
