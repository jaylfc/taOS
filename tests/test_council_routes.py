import pytest


@pytest.mark.asyncio
class TestCouncilRoutes:
    async def test_list_roles_returns_seeded_roles(self, client, app):
        roles_resp = await client.get("/api/council/roles")
        assert roles_resp.status_code == 200
        roles = roles_resp.json()
        assert len(roles) == 10
        slugs = {r["slug"] for r in roles}
        expected = {
            "coder", "reviewer", "writer", "editor", "summarizer",
            "translator", "researcher", "planner", "critic", "data_analyst",
        }
        assert slugs == expected

    async def test_list_roles_has_expected_fields(self, client, app):
        roles_resp = await client.get("/api/council/roles")
        assert roles_resp.status_code == 200
        roles = roles_resp.json()
        for role in roles:
            assert "slug" in role
            assert "display_name" in role
            assert "description" in role
            assert "gauge_status" in role
            assert "builtin" in role

    async def test_list_members_returns_empty_when_none(self, client, app):
        members_resp = await client.get("/api/council/members")
        assert members_resp.status_code == 200
        assert members_resp.json() == []

    async def test_list_members_returns_added_members(self, client, app):
        store = app.state.council_members
        if store._db is not None:
            await store.close()
        await store.init()
        await store.add_member(
            canonical_id="agent-route-1",
            model_id="kilo-auto/free",
            provider="kilocode",
            roles=[{"role": "coder", "score": 90, "source": "local"}],
            autonomy={"coder": "propose"},
        )

        members_resp = await client.get("/api/council/members")
        assert members_resp.status_code == 200
        members = members_resp.json()
        assert len(members) == 1
        assert members[0]["canonical_id"] == "agent-route-1"
        assert members[0]["roles"] == [{"role": "coder", "score": 90, "source": "local"}]


@pytest.mark.asyncio
class TestCouncilGaugeRoutes:
    """GET/POST /api/council/gauges (jaylfc/taOS#2142 S3 backend)."""

    async def _init_gauge_store(self, app):
        store = app.state.council_gauges
        if store._db is not None:
            await store.close()
        await store.init()
        return store

    async def test_list_gauges_empty(self, client, app):
        await self._init_gauge_store(app)
        resp = await client.get("/api/council/gauges")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_post_gauge_recorded_and_listed(self, client, app):
        await self._init_gauge_store(app)
        post = await client.post("/api/council/gauges", json={
            "role_slug": "coder",
            "model_id": "hy3:free",
            "score": 85.0,
            "suite_version": "v1",
            "submitter": "taos-user-1",
        })
        assert post.status_code == 200
        body = post.json()
        assert body["id"]
        assert body["role_slug"] == "coder"
        assert body["score"] == 85.0
        assert body["trusted"] is False

        listed = await client.get("/api/council/gauges")
        assert listed.status_code == 200
        rows = listed.json()
        assert len(rows) == 1
        assert rows[0]["id"] == body["id"]
        assert rows[0]["model_id"] == "hy3:free"

    async def test_post_gauge_role_filter(self, client, app):
        await self._init_gauge_store(app)
        await client.post("/api/council/gauges", json={
            "role_slug": "coder", "model_id": "m1", "score": 80.0,
            "suite_version": "v1", "submitter": "u1",
        })
        await client.post("/api/council/gauges", json={
            "role_slug": "reviewer", "model_id": "m1", "score": 75.0,
            "suite_version": "v1", "submitter": "u1",
        })
        resp = await client.get("/api/council/gauges", params={"role": "coder"})
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 1
        assert rows[0]["role_slug"] == "coder"

    async def test_post_gauge_rejects_bad_role(self, client, app):
        await self._init_gauge_store(app)
        resp = await client.post("/api/council/gauges", json={
            "role_slug": "not-a-real-role", "model_id": "m1", "score": 80.0,
            "suite_version": "v1", "submitter": "u1",
        })
        assert resp.status_code == 400

    async def test_post_gauge_rejects_bad_score(self, client, app):
        await self._init_gauge_store(app)
        resp = await client.post("/api/council/gauges", json={
            "role_slug": "coder", "model_id": "m1", "score": 150.0,
            "suite_version": "v1", "submitter": "u1",
        })
        # score outside [0, 100] is a request-validation failure (422)
        assert resp.status_code == 422
