"""Adopt a moved agent on the controller, canonical_id unchanged.

After ``agent-registry import`` the controller knows a moved agent's registry
row but has no config entry for it, so the Agents app and taOStalk list
nothing, and it holds no credential this controller signed. ``POST
/api/agents/registry/adopt`` makes it a working local agent in one step.

Every test drives real in-process apps over HTTP: the exporter registers and
exports, the controller imports and adopts.
"""
from __future__ import annotations

import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from test_agent_registry_transfer import CONTROLLER_URL, SOURCE, _Node
from tinyagentos.agent_registry_store import mint_registry_token, verify_registry_token
from tinyagentos.app import create_app
from tinyagentos.config import load_config
from tinyagentos.migrations.agent_owner import assign_ownerless_agents
from tinyagentos.trace_store import TraceStoreRegistry

ADOPT = "/api/agents/registry/adopt"


class _Controller(_Node):
    async def start(self) -> None:
        await super().start()
        grants = self.app.state.agent_grants
        if grants._db is None:
            await grants.init()
        channels = self.app.state.chat_channels
        if channels._db is None:
            await channels.init()
        # The lifespan opens the trace registry; the governance audit writes there.
        self.app.state.trace_registry = TraceStoreRegistry(self.app.state.data_dir)

    async def stop(self) -> None:
        await self.app.state.agent_grants.close()
        await self.app.state.chat_channels.close()
        trace = getattr(self.app.state, "trace_registry", None)
        if trace is not None:
            await trace.close_all()
        await super().stop()

    def bearer(self, token: str) -> AsyncClient:
        return AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
            event_hooks=csrf_event_hooks(),
        )


@pytest_asyncio.fixture
async def pair(tmp_path):
    exporter = _Node(tmp_path / "exporter")
    controller = _Controller(tmp_path / "controller")
    await exporter.start()
    await controller.start()
    yield exporter, controller
    await exporter.stop()
    await controller.stop()


async def _move(exporter, controller, *, display_name="strata", handle="", owner=True,
                cutoff=True) -> str:
    """Register a row on the exporter and import it on the controller."""
    row = await exporter.store.register(
        framework="hermes", display_name=display_name, user_id=exporter.admin_id, handle=handle,
    )
    cid = row["canonical_id"]
    if cutoff:
        # A real moved row carries the source's rotation cutoff.
        await exporter.store.bump_token_min_iat(cid, int(time.time()))
    doc = (await exporter.admin.get("/api/agents/registry/export",
                                    params={"source": SOURCE})).json()
    doc["agents"] = [a for a in doc["agents"] if a["canonical_id"] == cid]
    body = {"document": doc}
    if owner:
        body["owner_user_id"] = controller.admin_id
    r = await controller.admin.post("/api/agents/registry/import", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["rows"] == [{"canonical_id": cid, "outcome": "imported"}]
    return cid


def _adopt_body(cid: str, **extra) -> dict:
    return {"canonical_id": cid, "model": "strata", "memory_mode": "both", **extra}


def _entry(controller, name):
    return next((a for a in controller.app.state.config.agents if a.get("name") == name), None)


class TestAdopt:
    @pytest.mark.asyncio
    async def test_adopt_writes_the_entry_with_the_same_id_and_returns_secrets(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)

        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["canonical_id"] == cid and body["name"] == "strata"
        assert body["token"] and body["local_token"] and body["llm_key"]
        assert r.headers.get("cache-control") == "no-store"

        entry = _entry(controller, "strata")
        assert entry["registry_canonical_id"] == cid
        assert entry["framework"] == "hermes" and entry["model"] == "strata"
        assert entry["llm_key"] == body["llm_key"]
        # The entry is on disk, not only in memory.
        on_disk = load_config(controller.app.state.config.config_path)
        assert any(a.get("registry_canonical_id") == cid for a in on_disk.agents)

    @pytest.mark.asyncio
    async def test_adopted_agent_is_listed_in_agents_and_taostalk(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        assert (await controller.admin.post(ADOPT, json=_adopt_body(cid))).status_code == 200

        listed = (await controller.admin.get("/api/agents")).json()
        mine = [a for a in listed if a.get("name") == "strata"]
        assert len(mine) == 1 and mine[0]["registry_canonical_id"] == cid
        assert "llm_key" not in mine[0]
        # taOStalk (Messages) lists GET /api/agents?include_guests=1.
        talk = (await controller.admin.get("/api/agents", params={"include_guests": 1})).json()
        assert [a.get("registry_canonical_id") for a in talk if a.get("name") == "strata"] == [cid]
        # Messages opens the agent's 1:1 DM channel, created as a deploy does.
        channel_id = _entry(controller, "strata")["chat_channel_id"]
        channel = await controller.app.state.chat_channels.get_channel(channel_id)
        assert channel["type"] == "dm" and "strata" in channel["members"]

    @pytest.mark.asyncio
    async def test_adopted_id_survives_a_controller_restart(self, pair, tmp_path):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        assert (await controller.admin.post(ADOPT, json=_adopt_body(cid))).status_code == 200
        # Control: an entry WITHOUT a registry id, as POST /api/agents writes it,
        # is what the migration does assign (and mint an id for).
        config = controller.app.state.config
        config.agents.append({"name": "unlinked", "framework": "none"})
        from tinyagentos.config import save_config_locked
        await save_config_locked(config, config.config_path)
        rows_before = await controller.row_count()

        # A second app on the same data dir reads config.yaml from disk and
        # runs the start-up agent_owner migration, as a controller restart does.
        again = create_app(data_dir=controller.app.state.config.config_path.parent)
        store = again.state.agent_registry
        await store.init()
        try:
            assigned = await assign_ownerless_agents(again.state.config, store, again.state.auth)
            assert assigned == ["unlinked"]
            entry = next(a for a in again.state.config.agents if a.get("name") == "strata")
            assert entry["registry_canonical_id"] == cid
            cur = await store._db.execute("SELECT COUNT(*) FROM agent_registry")
            assert (await cur.fetchone())[0] == rows_before + 1
        finally:
            await store.close()

    @pytest.mark.asyncio
    async def test_an_ownerless_moved_row_gets_the_adopter_and_keeps_its_id(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller, owner=False)
        # Without --owner-user-id the row names the SOURCE machine's user.
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 409, r.text
        assert "owner" in r.json()["error"]
        await controller.store._db.execute(
            "UPDATE agent_registry SET user_id = '' WHERE canonical_id = ?", (cid,))
        await controller.store._db.commit()
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 200, r.text
        assert (await controller.store.get(cid))["user_id"] == controller.admin_id

    @pytest.mark.asyncio
    async def test_the_three_credentials_work_on_this_controller(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        body = (await controller.admin.post(ADOPT, json=_adopt_body(cid))).json()

        _priv, pub = controller.app.state.agent_registry_keypair
        claims = verify_registry_token(body["token"], pub)
        assert claims["sub"] == cid
        row = await controller.store.get(cid)
        assert claims["iat"] >= row["token_min_iat"] > 0
        _epriv, epub = exporter.app.state.agent_registry_keypair
        with pytest.raises(ValueError):
            verify_registry_token(body["token"], epub)

        auth = controller.app.state.auth
        assert auth.get_local_token_binding(body["local_token"]) == ("strata", cid)

        # The deployed-agent runtime path maps the JWT to the adopted entry.
        async with controller.bearer(body["token"]) as jwt_client:
            r = await jwt_client.post("/api/trace", json={"agent_name": "someone-else",
                                                          "kind": "message_out"})
            assert r.status_code == 200, r.text
            assert r.json()["agent_name"] == "strata"
        old = mint_registry_token(cid, _epriv, user_id=controller.admin_id, framework="hermes")
        async with controller.bearer(old) as old_client:
            r = await old_client.post("/api/trace", json={"agent_name": "strata",
                                                          "kind": "message_out"})
            assert r.status_code == 401
        async with controller.bearer(body["local_token"]) as local_client:
            r = await local_client.get("/api/agents/strata")
            assert r.status_code == 200, r.text
        async with controller.bearer(body["llm_key"]) as key_client:
            r = await key_client.get("/api/agents/me/models")
            assert r.status_code == 200, r.text
            assert r.json()["current"] == "strata"

    @pytest.mark.asyncio
    async def test_memory_grants_are_added_as_deploy_does(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        assert (await controller.admin.post(ADOPT, json=_adopt_body(cid))).status_code == 200
        grants = controller.app.state.agent_grants
        assert "memory_read" in {g["scope"] for g in await grants.list_grants(cid)}
        shelves = {(g["scope"], g["shelf"]) for g in await grants.list_shelf_grants(cid)}
        assert ("memory:shelf", "strata") in shelves

    @pytest.mark.asyncio
    async def test_adoption_is_audited_without_secrets(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        body = (await controller.admin.post(ADOPT, json=_adopt_body(cid))).json()
        ts = await controller.app.state.trace_registry.get("taos-governance")
        events = [e["payload"] for e in await ts.list(kind="governance", limit=50)
                  if isinstance(e.get("payload"), dict) and e["payload"].get("canonical_id") == cid]
        assert [e["action"] for e in events] == ["adopt-moved"]
        assert events[0]["actor_user_id"] == controller.admin_id
        assert events[0]["imported_from"] == SOURCE and events[0]["name"] == "strata"
        dumped = json.dumps(events)
        for secret in (body["token"], body["local_token"], body["llm_key"]):
            assert secret not in dumped


class TestHostLocalToken:
    @pytest.mark.asyncio
    async def test_the_host_local_token_can_adopt(self, pair):
        """The runbook path on a controller: taosctl with the host local token."""
        exporter, controller = pair
        cid = await _move(exporter, controller)
        async with controller.bearer(controller.app.state.auth.get_local_token()) as host:
            r = await host.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 200, r.text
        assert (await controller.store.get(cid))["user_id"] == controller.admin_id
        ts = await controller.app.state.trace_registry.get("taos-governance")
        events = [e["payload"] for e in await ts.list(kind="governance", limit=50)
                  if isinstance(e.get("payload"), dict) and e["payload"].get("canonical_id") == cid]
        assert [e["actor_user_id"] for e in events] == [controller.admin_id]


class TestRefusals:
    @pytest.mark.asyncio
    async def test_unknown_canonical_id_is_404(self, pair):
        _exporter, controller = pair
        r = await controller.admin.post(ADOPT, json=_adopt_body("nobody-20260101-000000"))
        assert r.status_code == 404
        assert controller.app.state.config.agents == []

    @pytest.mark.asyncio
    async def test_a_row_registered_here_is_not_a_moved_agent(self, pair):
        _exporter, controller = pair
        row = await controller.store.register(framework="hermes", display_name="local",
                                              user_id=controller.admin_id)
        r = await controller.admin.post(ADOPT, json=_adopt_body(row["canonical_id"]))
        assert r.status_code == 409
        assert "imported" in r.json()["error"]
        assert controller.app.state.config.agents == []

    @pytest.mark.asyncio
    async def test_an_inactive_row_is_refused(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        await controller.store.set_status(cid, "suspended")
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 409
        assert controller.app.state.config.agents == []

    @pytest.mark.asyncio
    async def test_a_row_that_is_not_a_deployed_agent_is_refused(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        await controller.store._db.execute(
            "UPDATE agent_registry SET origin = 'external-selfjoin' WHERE canonical_id = ?", (cid,))
        await controller.store._db.commit()
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 409
        assert "origin" in r.json()["error"]
        assert controller.app.state.config.agents == []

    @pytest.mark.asyncio
    async def test_a_second_adopt_is_409(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        assert (await controller.admin.post(ADOPT, json=_adopt_body(cid))).status_code == 200
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid, name="strata-two"))
        assert r.status_code == 409
        assert [a["name"] for a in controller.app.state.config.agents] == ["strata"]

    @pytest.mark.asyncio
    async def test_a_config_entry_already_holding_the_id_is_409(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        controller.app.state.config.agents.append(
            {"name": "linked", "registry_canonical_id": cid})
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 409
        assert [a["name"] for a in controller.app.state.config.agents] == ["linked"]

    @pytest.mark.asyncio
    async def test_non_admins_are_403(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        other = await _move(exporter, controller, display_name="other")
        assert (await controller.member.post(ADOPT, json=_adopt_body(cid))).status_code == 403
        body = (await controller.admin.post(ADOPT, json=_adopt_body(other))).json()
        # Neither credential of an adopted agent may adopt another.
        for token in (body["local_token"], body["token"]):
            async with controller.bearer(token) as agent_client:
                r = await agent_client.post(ADOPT, json=_adopt_body(cid))
                assert r.status_code in (401, 403), r.text
        assert _entry(controller, "strata") is None

    @pytest.mark.asyncio
    async def test_a_name_held_by_a_config_agent_is_409_and_leaves_its_token(self, pair):
        exporter, controller = pair
        first = await _move(exporter, controller)
        body = (await controller.admin.post(ADOPT, json=_adopt_body(first))).json()
        second = await _move(exporter, controller, display_name="strata-2")
        r = await controller.admin.post(ADOPT, json=_adopt_body(second, name="strata"))
        assert r.status_code == 409
        assert "strata" in r.json()["error"]
        # The refused adopt never re-minted the name's token.
        auth = controller.app.state.auth
        assert auth.get_local_token_binding(body["local_token"]) == ("strata", first)
        assert await controller.app.state.agent_grants.list_grants(second) == []

    @pytest.mark.asyncio
    async def test_a_name_held_as_another_active_handle_is_409(self, pair):
        exporter, controller = pair
        held = await controller.store.register(framework="claude-code", display_name="quick",
                                               user_id=controller.admin_id, handle="@QuickFix")
        assert held["status"] == "active"
        cid = await _move(exporter, controller)
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid, name="quickfix"))
        assert r.status_code == 409
        assert "handle" in r.json()["error"]
        assert controller.app.state.config.agents == []

    @pytest.mark.asyncio
    async def test_a_name_that_is_not_a_slug_is_refused_not_renamed(self, pair):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid, name="Strata Agent"))
        assert r.status_code == 422
        assert controller.app.state.config.agents == []

    @pytest.mark.asyncio
    async def test_a_failure_part_way_leaves_nothing_behind(self, pair, monkeypatch):
        exporter, controller = pair
        cid = await _move(exporter, controller)
        grants = controller.app.state.agent_grants
        proxy = controller.app.state.llm_proxy
        minted = []
        real_mint = proxy.create_agent_key

        async def _mint(*a, **k):
            key = await real_mint(*a, **k)
            minted.append(key)
            return key

        monkeypatch.setattr(proxy, "create_agent_key", _mint)

        async def _boom(*_a, **_k):
            raise RuntimeError("disk full")

        monkeypatch.setattr(grants, "add_shelf_grant", _boom)
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 500
        assert "secret" not in r.text
        assert controller.app.state.config.agents == []
        assert await grants.list_grants(cid) == []
        bindings = controller.app.state.auth._local_token_agent_path()
        assert not bindings.exists() or "strata" not in bindings.read_text()
        assert len(minted) == 1 and proxy._keystore().lookup(minted[0]) is None
        assert not controller.app.state.taosmd_agent_registry.agent_exists("strata")
        # Nothing was claimed: the same adopt succeeds once the fault is gone.
        monkeypatch.undo()
        r = await controller.admin.post(ADOPT, json=_adopt_body(cid))
        assert r.status_code == 200, r.text
