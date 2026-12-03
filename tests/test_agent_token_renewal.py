"""Deployed agents keep a working registry token without anyone restarting them.

Covers the in-container renewer (half-life refresh, atomic 0600 swap, pick-up
without a restart), the controller's start-up/daily re-issue pass (active
deployed agents only, a revoke is never undone), the API/CLI field, and the
upgrade case: an agent deployed before tokens expired keeps working past day 44.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import pathlib
import stat
import time
import urllib.error

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos import agent_token_renewal as atr
from tinyagentos.agent_registry_store import (
    AGENT_TOKEN_REFRESH_GRACE_SECONDS,
    AGENT_TOKEN_TTL_SECONDS,
    mint_registry_token,
    verify_registry_token,
)

from test_agent_registry import feeds_client  # noqa: F401
from test_agent_token_expiry import _token_without_exp

DAY = 24 * 3600

_spec = importlib.util.spec_from_file_location(
    "agent_token_renewer_under_test",
    pathlib.Path(atr.__file__).parent / "scripts" / "agent_token_renewer.py",
)
renewer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(renewer)


def _keys(app):
    return app.state.agent_registry_keypair


async def _agent(app, uid, **kw):
    rec = await app.state.agent_registry.register(
        framework="none", display_name="Runner", user_id=uid, **kw
    )
    return rec["canonical_id"]


def _cfg(cid, status="running", name="runner"):
    return {"name": name, "registry_canonical_id": cid, "status": status}


class FakeOps:
    """A container's token file and renewer, in memory."""

    def __init__(self, held=None, installed=False, on_read=None, fail_handover=False):
        self.held = held
        self.installed = installed
        self.on_read = on_read
        self.fail_handover = fail_handover
        self.handed = []

    async def read_token(self, agent):
        if self.on_read:
            await self.on_read()
        return self.held

    async def renewer_installed(self, agent):
        return self.installed

    async def bridge_url(self, agent):
        return "http://127.0.0.1:6969"

    async def hand_over(self, agent, token, bridge_url):
        if self.fail_handover:
            raise RuntimeError("incus exec failed")
        self.held = token
        self.installed = True
        self.handed.append(token)


def _fake_clock(monkeypatch, start):
    box = {"now": float(start)}
    monkeypatch.setattr(time, "time", lambda: box["now"])
    return box


# ---------------------------------------------------------------------------
# The renewer that runs in the container
# ---------------------------------------------------------------------------

def _tok(priv, iat, exp=None):
    return mint_registry_token("agent-x", priv, iat=iat, exp=exp)


@pytest.fixture
def priv(tmp_path):
    from tinyagentos.agent_registry_store import load_or_create_signing_keypair

    import tempfile
    return load_or_create_signing_keypair(__import__("pathlib").Path(tempfile.mkdtemp()))[0]


def test_renewer_waits_until_half_life_then_swaps_the_file_atomically(tmp_path, priv):
    path = str(tmp_path / "tok")
    now = 10_000_000
    old = _tok(priv, now)
    renewer.write_atomic(path, old)
    calls = []

    def post(url, token):
        calls.append((url, token))
        fresh = _tok(priv, now + 16 * DAY)
        return {"token": fresh, "expires_at": now + 46 * DAY}

    # day 14: not due, no call
    assert renewer.renew_once(path, "http://c", now=now + 14 * DAY, post=post) == "ok"
    assert calls == []
    # day 15 (half of 30): renews with the current token
    assert renewer.renew_once(path, "http://c", now=now + 15 * DAY, post=post) == "renewed"
    assert calls == [("http://c", old)]
    on_disk = open(path).read()
    assert on_disk != old and renewer.decode_claims(on_disk)["iat"] == now + 16 * DAY
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    status = json.load(open(path + ".status"))
    assert status["expires_at"] == now + 46 * DAY and status["renewed_at"] == now + 15 * DAY
    # no temp files left next to it
    assert sorted(p.name for p in tmp_path.iterdir()) == ["tok", "tok.status"]


def test_a_refused_or_unreachable_refresh_never_touches_the_token_file(tmp_path, priv):
    path = str(tmp_path / "tok")
    old = _tok(priv, 1_000_000)
    renewer.write_atomic(path, old)
    now = 1_000_000 + 40 * DAY  # already lapsed

    def refused(url, token):
        raise urllib.error.HTTPError(url, 401, "no", {}, None)

    def down(url, token):
        raise urllib.error.URLError("unreachable")

    assert renewer.renew_once(path, "http://c", now=now, post=refused) == "error"
    assert open(path).read() == old
    assert "401" in json.load(open(path + ".status"))["last_error"]
    assert renewer.renew_once(path, "http://c", now=now, post=down) == "error"
    assert open(path).read() == old


def test_first_start_seeds_the_file_from_the_environment(tmp_path, priv):
    path = str(tmp_path / "sub" / "tok")
    seed = _tok(priv, 5_000_000)
    got = renewer.read_token(path, env={"TAOS_AGENT_TOKEN": seed})
    assert got == seed and open(path).read() == seed
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    # once the file exists it wins over a stale env value
    renewer.write_atomic(path, "newer.tok.en")
    assert renewer.read_token(path, env={"TAOS_AGENT_TOKEN": seed}) == "newer.tok.en"


@pytest.mark.asyncio
async def test_renewer_against_the_real_refresh_route_keeps_a_running_agent_authorised(
    feeds_client, tmp_path, monkeypatch
):
    app = feeds_client._app
    cid = await _agent(app, feeds_client._test_admin_uid)
    grants = app.state.agent_grants
    if grants._db is None:
        await grants.init()
    await grants.add_grant(cid, "a2a_send")
    priv_pem, pub = _keys(app)
    t0 = int(time.time())
    clock = _fake_clock(monkeypatch, t0)
    path = str(tmp_path / "agent_token")
    renewer.write_atomic(path, mint_registry_token(cid, priv_pem, iat=t0))
    loop = asyncio.get_running_loop()

    def post(url, token):
        async def go():
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                r = await c.post("/api/agents/registry/refresh-token",
                                 headers={"Authorization": f"Bearer {token}"})
                r.raise_for_status()
                return r.json()
        return asyncio.run_coroutine_threadsafe(go(), loop).result(30)

    async def authorised():
        # the "agent": re-reads its file each time it needs the token
        tok = open(path).read().strip()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/api/a2a/bus/send", json={"thread": "t", "body": "x"},
                             headers={"Authorization": f"Bearer {tok}"})
        return r.status_code != 401

    for day in range(0, 95):
        clock["now"] = t0 + day * DAY
        await asyncio.to_thread(renewer.renew_once, path, "http://c", now=clock["now"], post=post)
        assert await authorised(), f"agent token stopped working on day {day}"


# ---------------------------------------------------------------------------
# The controller pass
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_pass_reissues_an_active_agent_near_expiry_and_hands_it_over(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, pub = _keys(app)
    now = int(time.time())
    old = mint_registry_token(cid, priv_pem, iat=now - 25 * DAY)  # 5 days left
    ops = FakeOps(held=old, installed=True)

    out = await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)

    assert out["reissued"] == 1 and len(ops.handed) == 1
    claims = verify_registry_token(ops.handed[0], pub)
    assert claims["sub"] == cid and claims["exp"] >= now + AGENT_TOKEN_TTL_SECONDS - 5
    st = (await reg.list_token_state())[cid]
    assert st["expires_at"] == claims["exp"] and st["issued_by"] == "controller"
    # the old token is not superseded: nothing moved the cutoff
    assert not (await reg.get(cid)).get("token_min_iat")


@pytest.mark.asyncio
async def test_pass_leaves_a_healthy_agent_alone(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    ops = FakeOps(held=mint_registry_token(cid, priv_pem, iat=int(time.time()) - DAY), installed=True)
    out = await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
    assert out["ok"] == 1 and ops.handed == []


@pytest.mark.asyncio
async def test_pass_installs_the_renewer_on_an_agent_deployed_before_renewal_existed(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    ops = FakeOps(held=mint_registry_token(cid, priv_pem, iat=int(time.time())), installed=False)
    out = await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
    assert out["reissued"] == 1 and ops.installed is True


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["revoked", "suspended", "pending", "rejected"])
async def test_pass_never_touches_a_non_active_identity(feeds_client, how):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    if how == "revoked":
        await reg.revoke(cid)
    else:
        await reg._db.execute("UPDATE agent_registry SET status = ? WHERE canonical_id = ?", (how, cid))
        await reg._db.commit()
    before = await reg.get(cid)
    n_rows = len(await reg.list_all())
    ops = FakeOps(held=mint_registry_token(cid, priv_pem, iat=int(time.time()) - 40 * DAY))
    out = await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
    assert out["reissued"] == 0 and ops.handed == []
    assert await reg.get(cid) == before
    assert len(await reg.list_all()) == n_rows
    assert cid not in await reg.list_token_state()


@pytest.mark.asyncio
@pytest.mark.parametrize("config_status", ["archived", "deploying", "failed", "stopped"])
async def test_pass_skips_agents_that_are_not_running(feeds_client, config_status):
    app = feeds_client._app
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    ops = FakeOps(held=None)
    out = await atr.run_reissue_pass(
        registry=app.state.agent_registry, agents=[_cfg(cid, status=config_status)],
        signing_key_pem=priv_pem, ops=ops)
    assert out["skipped"] == 1 and ops.handed == []


@pytest.mark.asyncio
async def test_pass_skips_ownerless_and_non_deployed_identities(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    priv_pem, _ = _keys(app)
    ownerless = await _agent(app, "")
    internal = await _agent(app, feeds_client._test_admin_uid, origin="taos-controller", allow_reserved=True)
    ops = FakeOps(held=None)
    out = await atr.run_reissue_pass(
        registry=reg, agents=[_cfg(ownerless, name="a"), _cfg(internal, name="b")],
        signing_key_pem=priv_pem, ops=ops)
    assert out["skipped"] == 2 and ops.handed == []


@pytest.mark.asyncio
async def test_a_revoke_landing_mid_pass_is_not_undone(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)

    async def revoke_now():
        await reg.revoke(cid)

    ops = FakeOps(held=mint_registry_token(cid, priv_pem, iat=int(time.time()) - 40 * DAY),
                  on_read=revoke_now)
    out = await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
    assert ops.handed == [] and out["reissued"] == 0
    assert (await reg.get(cid))["status"] == "revoked"


@pytest.mark.asyncio
async def test_reissue_never_predates_the_identitys_cutoff(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, pub = _keys(app)
    cutoff = int(time.time()) + 3
    await reg.bump_token_min_iat(cid, cutoff)
    ops = FakeOps(held=None)
    await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
    assert verify_registry_token(ops.handed[0], pub)["iat"] >= cutoff
    assert (await reg.get(cid))["token_min_iat"] == cutoff


@pytest.mark.asyncio
async def test_a_failed_handover_is_recorded_and_reported_not_ok(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    ops = FakeOps(held=None, fail_handover=True)
    out = await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
    assert out["failed"] == 1
    r = await feeds_client.get("/api/agents/registry/token-health")
    row = next(a for a in r.json()["agents"] if a["canonical_id"] == cid)
    assert row["token_state"] == "unknown" and "incus exec failed" in row["token_last_error"]
    assert row in r.json()["lapsing"]


@pytest.mark.asyncio
async def test_the_loop_runs_a_pass_at_start_and_survives_a_bad_pass(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    ops = FakeOps(held=None)
    calls = {"n": 0}

    def agents():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("config unreadable")
        return [_cfg(cid)]

    task = asyncio.create_task(atr.run_reissue_loop(
        registry=reg, get_agents=agents, signing_key_pem=priv_pem, ops=ops,
        interval=0.05, first_delay=0))
    try:
        for _ in range(100):
            if ops.handed:
                break
            await asyncio.sleep(0.05)
    finally:
        task.cancel()
    assert ops.handed, "the loop never recovered from a failed pass"


# ---------------------------------------------------------------------------
# API field
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_token_health_lists_agents_lapsing_within_seven_days(feeds_client):
    app = feeds_client._app
    reg = app.state.agent_registry
    soon = await _agent(app, feeds_client._test_admin_uid)
    fine = await _agent(app, feeds_client._test_admin_uid)
    nothing = await _agent(app, feeds_client._test_admin_uid)
    revoked = await _agent(app, feeds_client._test_admin_uid)
    now = int(time.time())
    await reg.record_token_issue(soon, now + 3 * DAY, "deploy")
    await reg.record_token_issue(fine, now + 20 * DAY, "deploy")
    await reg.record_token_issue(revoked, now + 1 * DAY, "deploy")
    await reg.revoke(revoked)

    body = (await feeds_client.get("/api/agents/registry/token-health")).json()
    by_id = {a["canonical_id"]: a for a in body["agents"]}
    assert by_id[soon]["token_state"] == "lapsing"
    assert by_id[fine]["token_state"] == "ok"
    assert by_id[nothing]["token_state"] == "unknown"  # never reported as ok
    assert revoked not in by_id
    assert {a["canonical_id"] for a in body["lapsing"]} >= {soon, nothing}
    assert fine not in {a["canonical_id"] for a in body["lapsing"]}
    assert body["lapsing_within_days"] == 7

    rows = {r["canonical_id"]: r for r in (await feeds_client.get("/api/agents/registry")).json()}
    assert rows[soon]["token_state"] == "lapsing" and rows[soon]["token_expires_at"] == now + 3 * DAY


@pytest.mark.asyncio
async def test_a_refresh_by_the_agent_updates_what_the_api_reports(feeds_client):
    app = feeds_client._app
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    old = mint_registry_token(cid, priv_pem, iat=int(time.time()) - 28 * DAY)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        r = await bare.post("/api/agents/registry/refresh-token", headers={"Authorization": f"Bearer {old}"})
    assert r.status_code == 200
    body = (await feeds_client.get("/api/agents/registry/token-health")).json()
    row = next(a for a in body["agents"] if a["canonical_id"] == cid)
    assert row["token_state"] == "ok" and row["token_expires_at"] == r.json()["expires_at"]
    assert row["token_issued_by"] == "agent"


@pytest.mark.asyncio
async def test_an_existing_registry_database_gains_the_state_table(tmp_path):
    from tinyagentos.agent_registry_store import AgentRegistryStore

    path = tmp_path / "agent_registry.db"
    store = AgentRegistryStore(path)
    await store.init()
    rec = await store.register(framework="none", display_name="Old", user_id="u1")
    await store._db.execute("DROP TABLE agent_token_state")  # a database from before this change
    await store._db.commit()
    await store.close()

    store = AgentRegistryStore(path)
    await store.init()
    assert (await store.get(rec["canonical_id"]))["display_name"] == "Old"
    assert await store.list_token_state() == {}
    await store.record_token_issue(rec["canonical_id"], 123, "deploy")
    await store.record_token_issue(rec["canonical_id"], 100, "deploy")  # an older one never wins
    assert (await store.list_token_state())[rec["canonical_id"]]["expires_at"] == 123
    await store.close()


def test_taosctl_has_a_token_health_verb():
    import argparse

    from tinyagentos.cli.taosctl.commands import agents

    top = argparse.ArgumentParser()
    agents.register(top.add_subparsers())
    args = top.parse_args(["agents", "token-health"])

    class C:
        def get(self, path):
            return path

    assert args.func(args, C()) == "/api/agents/registry/token-health"


# ---------------------------------------------------------------------------
# Upgrade: an agent deployed before agent tokens expired
# ---------------------------------------------------------------------------

async def _upgrade_run(feeds_client, monkeypatch, kind, *, controller_pass, days=120):
    """Run an old install forward day by day; return the first day the agent got a 401 (or None)."""
    app = feeds_client._app
    reg = app.state.agent_registry
    cid = await _agent(app, feeds_client._test_admin_uid)
    grants = app.state.agent_grants
    if grants._db is None:
        await grants.init()
    await grants.add_grant(cid, "a2a_send")
    priv_pem, _ = _keys(app)
    t0 = int(time.time())
    clock = _fake_clock(monkeypatch, t0)
    # The container as the old release left it, no renewer, and the controller
    # has no record of the token: either a token with no exp (before #4588) or a
    # 30-day token nothing renews (#4588 as shipped).
    old = _token_without_exp(cid, priv_pem, t0) if kind == "no_exp" else mint_registry_token(cid, priv_pem, iat=t0)
    ops = FakeOps(held=old, installed=False)
    await reg._db.execute("DELETE FROM agent_token_state")
    await reg._db.commit()

    async def agent_call():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            return (await c.post("/api/a2a/bus/send", json={"thread": "t", "body": "x"},
                                 headers={"Authorization": f"Bearer {ops.held}"})).status_code

    # upgrade day: the controller starts and runs its first pass
    clock["now"] = t0 + 1 * DAY
    if controller_pass:
        await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
        assert ops.installed, "the first pass did not give the old agent a renewer"
    # the agent's own renewer runs hourly in the container; the controller's pass is daily
    loop = asyncio.get_running_loop()

    def post(url, token):
        async def go():
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                r = await c.post("/api/agents/registry/refresh-token",
                                 headers={"Authorization": f"Bearer {token}"})
                r.raise_for_status()
                return r.json()
        return asyncio.run_coroutine_threadsafe(go(), loop).result(30)

    import tempfile
    tokfile = os.path.join(tempfile.mkdtemp(), "agent_token")
    for day in range(1, days):
        clock["now"] = t0 + day * DAY
        if controller_pass:
            renewer.write_atomic(tokfile, ops.held)
            await asyncio.to_thread(renewer.renew_once, tokfile, "http://c", now=clock["now"], post=post)
            ops.held = open(tokfile).read()
            await atr.run_reissue_pass(registry=reg, agents=[_cfg(cid)], signing_key_pem=priv_pem, ops=ops)
        if await agent_call() == 401:
            return day
    return None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["no_exp", "exp_4588"])
async def test_agent_deployed_before_renewal_existed_keeps_working_past_day_44(
    feeds_client, monkeypatch, kind
):
    assert await _upgrade_run(feeds_client, monkeypatch, kind, controller_pass=True) is None


@pytest.mark.asyncio
async def test_negative_control_without_the_pass_a_4588_agent_dies_in_its_second_month(
    feeds_client, monkeypatch
):
    """The same harness with the fix switched off shows the failure it guards against."""
    day = await _upgrade_run(feeds_client, monkeypatch, "exp_4588", controller_pass=False)
    assert day is not None and day <= 31


@pytest.mark.asyncio
async def test_without_the_pass_a_token_past_its_lifetime_and_grace_is_dead(feeds_client, monkeypatch):
    """The failure this change prevents: nothing renews, the agent dies at day 44."""
    app = feeds_client._app
    cid = await _agent(app, feeds_client._test_admin_uid)
    priv_pem, _ = _keys(app)
    t0 = int(time.time())
    tok = mint_registry_token(cid, priv_pem, iat=t0)
    clock = _fake_clock(monkeypatch, t0 + AGENT_TOKEN_TTL_SECONDS + AGENT_TOKEN_REFRESH_GRACE_SECONDS + DAY)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/api/agents/registry/refresh-token", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401 and clock["now"] > t0
