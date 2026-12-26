import pytest
import pytest_asyncio

from tinyagentos.council.member_store import MemberStore
from tinyagentos.council.role_registry import RoleRegistry
from tinyagentos.council.gauge_store import GaugeStore


@pytest_asyncio.fixture
async def role_registry(tmp_path):
    store = RoleRegistry(tmp_path / "council_roles.db")
    await store.init()
    yield store
    await store.close()


@pytest_asyncio.fixture
async def member_store(tmp_path):
    store = MemberStore(tmp_path / "council_members.db")
    await store.init()
    yield store
    await store.close()


@pytest_asyncio.fixture
async def gauge_store(tmp_path):
    store = GaugeStore(tmp_path / "council_gauges.db")
    await store.init()
    yield store
    await store.close()


@pytest.mark.asyncio
class TestRoleRegistry:
    async def test_seeds_ten_roles(self, role_registry):
        roles = await role_registry.list_roles()
        assert len(roles) == 10
        slugs = {r["slug"] for r in roles}
        expected = {
            "coder", "reviewer", "writer", "editor", "summarizer",
            "translator", "researcher", "planner", "critic", "data_analyst",
        }
        assert slugs == expected

    async def test_get_existing_role(self, role_registry):
        role = await role_registry.get_role("coder")
        assert role is not None
        assert role["display_name"] == "Coder"
        assert role["gauge_status"] == "proven"
        assert role["builtin"] is True

    async def test_get_missing_role_returns_none(self, role_registry):
        role = await role_registry.get_role("nonexistent")
        assert role is None

    async def test_roles_sorted_by_slug(self, role_registry):
        roles = await role_registry.list_roles()
        slugs = [r["slug"] for r in roles]
        assert slugs == sorted(slugs)

    async def test_proven_roles_have_suite_version(self, role_registry):
        roles = await role_registry.list_roles()
        proven = [r for r in roles if r["gauge_status"] == "proven"]
        for r in proven:
            assert r["suite_version"] is not None

    async def test_provisional_roles_have_null_suite_version(self, role_registry):
        roles = await role_registry.list_roles()
        provisional = [r for r in roles if r["gauge_status"] == "provisional"]
        for r in provisional:
            assert r["suite_version"] is None


@pytest.mark.asyncio
class TestMemberStore:
    async def test_add_and_list_member(self, member_store):
        member = await member_store.add_member(
            canonical_id="agent-001",
            model_id="kilo-auto/free",
            provider="kilocode",
            roles=[{"role": "coder", "score": 85, "source": "local"}],
            autonomy={"coder": "propose"},
        )
        assert member["status"] == "active"
        assert member["id"] is not None

        members = await member_store.list_members()
        assert len(members) == 1
        assert members[0]["canonical_id"] == "agent-001"
        assert members[0]["model_id"] == "kilo-auto/free"
        assert members[0]["roles"] == [{"role": "coder", "score": 85, "source": "local"}]
        assert members[0]["autonomy"] == {"coder": "propose"}

    async def test_get_member(self, member_store):
        created = await member_store.add_member(
            canonical_id="agent-002",
            model_id="stepflash:free",
            provider="kilocode",
            roles=[],
            autonomy={},
        )
        fetched = await member_store.get_member(created["id"])
        assert fetched is not None
        assert fetched["canonical_id"] == "agent-002"
        assert fetched["provider"] == "kilocode"

    async def test_get_missing_returns_none(self, member_store):
        assert await member_store.get_member("does-not-exist") is None

    async def test_list_empty(self, member_store):
        assert await member_store.list_members() == []

    async def test_duplicate_canonical_id_rejected(self, member_store):
        await member_store.add_member(
            canonical_id="agent-dup",
            model_id="m1",
            provider="p",
            roles=[],
            autonomy={},
        )
        with pytest.raises(Exception):
            await member_store.add_member(
                canonical_id="agent-dup",
                model_id="m2",
                provider="p",
                roles=[],
                autonomy={},
            )

    async def test_default_status_is_active(self, member_store):
        member = await member_store.add_member(
            canonical_id="agent-003",
            model_id="hy3:free",
            provider="kilocode",
            roles=[],
            autonomy={},
        )
        assert member["status"] == "active"


@pytest.mark.asyncio
class TestGaugeStore:
    """Gauges are the role-benchmark records that decide WHAT goes to WHOM
    (jaylfc/taOS#2142 S3): one row per (model_id, role) audition result,
    recorded by the submitting account, provisional until confirmed."""

    async def test_gauge_store_records_and_lists_role_benchmarks(self, gauge_store):
        recorded = await gauge_store.record_gauge(
            role_slug="coder",
            model_id="hy3:free",
            score=85.0,
            suite_version="v1",
            submitter="taos-user-1",
            trusted=False,
        )
        assert recorded["id"]
        assert recorded["role_slug"] == "coder"
        assert recorded["model_id"] == "hy3:free"
        assert recorded["score"] == 85.0
        assert recorded["suite_version"] == "v1"
        assert recorded["submitter"] == "taos-user-1"
        assert recorded["trusted"] is False
        assert recorded["recorded_at"]

        listed = await gauge_store.list_gauges()
        assert len(listed) == 1
        assert listed[0]["id"] == recorded["id"]
        # fields round-trip exactly
        for key in ("role_slug", "model_id", "score", "suite_version", "submitter", "trusted"):
            assert listed[0][key] == recorded[key]

    async def test_list_gauges_filtered_by_role(self, gauge_store):
        await gauge_store.record_gauge(role_slug="coder", model_id="m1", score=80.0,
                                       suite_version="v1", submitter="u1")
        await gauge_store.record_gauge(role_slug="reviewer", model_id="m2", score=70.0,
                                       suite_version="v1", submitter="u1")
        coders = await gauge_store.list_gauges(role_slug="coder")
        assert len(coders) == 1
        assert coders[0]["model_id"] == "m1"

    async def test_list_gauges_filtered_by_model(self, gauge_store):
        await gauge_store.record_gauge(role_slug="coder", model_id="m1", score=80.0,
                                       suite_version="v1", submitter="u1")
        await gauge_store.record_gauge(role_slug="reviewer", model_id="m1", score=75.0,
                                       suite_version="v1", submitter="u1")
        await gauge_store.record_gauge(role_slug="coder", model_id="m2", score=60.0,
                                       suite_version="v1", submitter="u1")
        m1 = await gauge_store.list_gauges(model_id="m1")
        assert len(m1) == 2
        assert {g["role_slug"] for g in m1} == {"coder", "reviewer"}

    async def test_re_record_same_model_role_keeps_history(self, gauge_store):
        first = await gauge_store.record_gauge(role_slug="coder", model_id="m1",
                                               score=70.0, suite_version="v1", submitter="u1")
        second = await gauge_store.record_gauge(role_slug="coder", model_id="m1",
                                                score=90.0, suite_version="v2", submitter="u1")
        assert second["id"] != first["id"]
        coders = await gauge_store.list_gauges(role_slug="coder", model_id="m1")
        # history is kept: both rows exist, newest recorded first
        assert len(coders) == 2
        assert coders[0]["score"] == 90.0
        assert coders[0]["suite_version"] == "v2"
        assert coders[1]["score"] == 70.0

    async def test_confirm_gauge_marks_trusted(self, gauge_store):
        recorded = await gauge_store.record_gauge(role_slug="writer", model_id="m9",
                                                  score=88.0, suite_version="v1", submitter="u1")
        assert recorded["trusted"] is False
        confirmed = await gauge_store.confirm_gauge(recorded["id"], confirmer="u2")
        assert confirmed is not None
        assert confirmed["trusted"] is True
        assert confirmed["confirmer"] == "u2"
        assert confirmed["confirmed_at"]

    async def test_get_missing_gauge_returns_none(self, gauge_store):
        assert await gauge_store.get_gauge("no-such-id") is None

    async def test_list_empty(self, gauge_store):
        assert await gauge_store.list_gauges() == []

    async def test_trusted_filter(self, gauge_store):
        await gauge_store.record_gauge(role_slug="coder", model_id="m1", score=80.0,
                                       suite_version="v1", submitter="u1", trusted=True)
        await gauge_store.record_gauge(role_slug="coder", model_id="m2", score=70.0,
                                       suite_version="v1", submitter="u1", trusted=False)
        trusted = await gauge_store.list_gauges(trusted=True)
        assert len(trusted) == 1
        assert trusted[0]["model_id"] == "m1"
