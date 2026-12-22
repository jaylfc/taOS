"""Delete, restore and purge of an agent that lives on another cluster machine,
through the real routes, with incus as a stand-in."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tests.test_deploy_remote_own_signin import (  # noqa: F401 - fixtures
    WORKER,
    _deploy,
    _record,
    cluster,
    incus,
)

QUALIFIED = f"{WORKER}:taos-agent-remy"


def _worker_client(app):
    """A cookie-less caller from the worker's address."""
    transport = ASGITransport(app=app, client=("192.0.2.20", 40000))
    return AsyncClient(transport=transport, base_url="http://127.0.0.1:6969")


async def _credential_codes(app, env, cid) -> dict[str, int]:
    """Present each credential the deployer injected to a route that takes it."""
    async with _worker_client(app) as remote:
        local = await remote.get(
            "/api/openclaw/bootstrap?agent=remy",
            headers={"Authorization": f"Bearer {env['TAOS_LOCAL_TOKEN']}"},
        )
        registry = await remote.get(
            f"/api/agents/registry/{cid}/scope-requests",
            headers={"Authorization": f"Bearer {env['TAOS_AGENT_TOKEN']}"},
        )
    return {"local": local.status_code, "registry": registry.status_code}


@pytest_asyncio.fixture(autouse=True)
async def real_identity_stores(app):
    """The registry and grants the deploy mints the agent's token from."""
    stores = (app.state.agent_registry, app.state.agent_grants, app.state.agent_scope_requests)
    opened = [s for s in stores if getattr(s, "_db", None) is None]
    for store in opened:
        await store.init()
    yield
    for store in opened:
        await store.close()


async def _deployed(client, app, incus):
    task = await _deploy(client, app)
    assert task["status"] == "success", task
    env = incus.env_set()
    cid = _record(app)["registry_canonical_id"]
    before = await _credential_codes(app, env, cid)
    assert before == {"local": 200, "registry": 200}, before
    incus.calls.clear()
    return env, cid


@pytest.mark.asyncio
async def test_delete_revokes_first_then_stops_on_the_worker_and_says_so(client, cluster, incus):
    env, cid = await _deployed(client, cluster, incus)
    during = []
    answer = incus._answer

    def _spy(args):
        if args[0] == "stop":
            auth = cluster.state.auth
            during.append(auth.get_local_token_agent(env["TAOS_LOCAL_TOKEN"]))
        return answer(args)

    incus._answer = _spy
    resp = await client.delete("/api/agents/remy")

    assert resp.status_code == 200, resp.text
    assert during == [None], "the token must be revoked before the container is touched"
    after = await _credential_codes(cluster, env, cid)
    assert 200 not in after.values(), after
    assert ["stop", QUALIFIED, "--force"] in [
        [a for a in c if a not in ("--project", "default")] for c in incus.calls
    ]
    assert not any(c[0] == "delete" for c in incus.calls), "delete archives"
    warning = resp.json()["warning"]
    assert "still exists" in warning and WORKER in warning and "stopped" in warning
    (entry,) = cluster.state.config.archived_agents
    assert entry["container_name"] == QUALIFIED


@pytest.mark.asyncio
async def test_delete_with_the_worker_away_still_revokes_and_says_it_may_run(client, cluster, incus):
    env, cid = await _deployed(client, cluster, incus)
    incus.unreachable = True

    resp = await client.delete("/api/agents/remy")

    assert resp.status_code == 200, resp.text
    warning = resp.json()["warning"]
    assert "may still be running" in warning and WORKER in warning
    after = await _credential_codes(cluster, env, cid)
    assert 200 not in after.values(), after
    (entry,) = cluster.state.config.archived_agents
    assert entry["container_name"] == QUALIFIED


@pytest.mark.asyncio
async def test_purge_keeps_the_entry_until_the_worker_container_is_gone(client, cluster, incus):
    await _deployed(client, cluster, incus)
    await client.delete("/api/agents/remy")
    (entry,) = cluster.state.config.archived_agents
    incus.delete_fails = True

    resp = await client.delete(f"/api/agents/archived/{entry['id']}")

    assert resp.status_code == 502, resp.text
    assert "still exists" in resp.json()["error"] and WORKER in resp.json()["error"]
    assert cluster.state.config.archived_agents == [entry]

    incus.delete_fails = False
    incus.calls.clear()
    resp = await client.delete(f"/api/agents/archived/{entry['id']}")

    assert resp.status_code == 200, resp.text
    assert any(c[0] == "delete" and QUALIFIED in c for c in incus.calls)
    assert cluster.state.config.archived_agents == []


@pytest.mark.asyncio
async def test_restore_of_a_remote_agent_is_refused_and_changes_nothing(client, cluster, incus):
    await _deployed(client, cluster, incus)
    await client.delete("/api/agents/remy")
    (entry,) = cluster.state.config.archived_agents
    incus.calls.clear()

    resp = await client.post(f"/api/agents/archived/{entry['id']}/restore")

    assert resp.status_code == 409, resp.text
    assert WORKER in resp.json()["error"]
    assert incus.calls == []
    assert cluster.state.config.archived_agents == [entry]


@pytest.mark.asyncio
async def test_a_failed_remote_deploy_leaves_no_working_token(client, cluster, incus):
    incus.version_answers = False
    task = await _deploy(client, cluster)
    assert task["status"] == "failed"
    env = incus.env_set()
    cid = _record(cluster)["registry_canonical_id"]

    after = await _credential_codes(cluster, env, cid)

    assert 200 not in after.values(), after
    assert cluster.state.auth.get_local_token_agent(env["TAOS_LOCAL_TOKEN"]) is None
