"""One plan at a time, and only the owner or an admin decides."""
from __future__ import annotations

import asyncio
import json

import pytest

pytestmark = pytest.mark.asyncio

ACTIONS = ("", "/retry", "/leave-out", "/stop")


async def _failed_one(farm, repo):
    """A paused plan: the first of two workers went back to its old version."""
    one = await farm.worker("one", load=0.1)
    two = await farm.worker("two", load=0.9)
    await farm.press()
    order = await one.order()
    await one.take(order)
    await one.come_back(repo.old, "rollback", "it did not start")
    await farm.until("one", "failed")
    return one, two


async def _agent_token(farm) -> str:
    auth, registry = farm.app.state.auth, farm.app.state.agent_registry
    record = await registry.register(framework="taosmd", display_name="bot", handle="@bot",
                                     user_id=auth.find_user("admin")["id"])
    farm.app.state.config.agents.append({"name": "bot", "registry_canonical_id": record["canonical_id"]})
    return auth.mint_agent_local_token("bot", record["canonical_id"])


async def test_two_presses_at_once_are_one_plan(farm_factory):
    async with farm_factory() as farm:
        await farm.worker("one")
        first, second = await asyncio.gather(farm.press(), farm.press())
        assert {first.status_code, second.status_code} == {202}
        assert first.json()["plan"]["id"] == second.json()["plan"]["id"]
        assert sorted([first.json()["created"], second.json()["created"]]) == [False, True]
        await farm.until("controller", "updating")
        await farm.quiet()
        assert len(farm.applied) == 1


async def test_the_database_itself_refuses_a_second_plan(tmp_path):
    """Two processes on one file: no lock in memory can see the other."""
    from tinyagentos.cluster_update.store import ClusterUpdateStore

    a, b = ClusterUpdateStore(tmp_path / "u.db"), ClusterUpdateStore(tmp_path / "u.db")
    await a.init()
    await b.init()
    try:
        made = await asyncio.gather(*(
            s.create({"target": t * 40, "scope": "cluster"}, [{"device_id": "c", "kind": "controller", "name": "c"}])
            for s, t in ((a, "a"), (b, "b"))))
        assert made[0][0]["id"] == made[1][0]["id"]
        assert sorted(created for _, created in made) == [False, True]
        async with a._db.execute("SELECT count(*) FROM update_plans") as cur:
            assert (await cur.fetchone())[0] == 1
    finally:
        await a.close()
        await b.close()


@pytest.mark.parametrize("who", ["member", "agent"])
async def test_only_the_owner_or_an_admin_decides(farm_factory, repo, who):
    async with farm_factory(current=True) as farm:
        one, _two = await _failed_one(farm, repo)
        device = (await farm.row("one"))["device"]
        before = await farm.plan()
        other = farm.as_member() if who == "member" else farm.bearer(await _agent_token(farm))
        async with other:
            for action in ACTIONS:
                got = await other.post(f"/api/updates/plan{action}", json={"device": device})
                assert got.status_code == 403, f"{who} {action}: {got.status_code} {got.text}"
            # reading is allowed, and shows no address of any machine
            seen = await other.get("/api/updates/plan")
            assert seen.status_code == 200 and "http" not in json.dumps(seen.json())
        after = await farm.plan()
        assert (after["id"], after["status"]) == (before["id"], "paused"), "a refused call changed the plan"
        assert (await farm.row("one"))["state"] == "failed"


async def test_nobody_without_a_sign_in_reads_or_starts(farm_factory):
    async with farm_factory() as farm:
        async with farm.bearer("not-a-token") as stranger:
            assert (await stranger.get("/api/updates/plan")).status_code == 401
            # refused as an agent that may not decide, before the token is even looked at
            assert (await stranger.post("/api/updates/plan", json={})).status_code == 403
            assert farm.applied == [] and await farm.plan() is None
        assert (await farm.client.get("/api/updates/plan")).status_code == 200


async def test_an_agent_with_a_registry_token_reads(farm_factory):
    from tinyagentos.agent_registry_store import mint_registry_token

    async with farm_factory() as farm:
        registry = farm.app.state.agent_registry
        record = await registry.register(framework="taosmd", display_name="far", handle="@far",
                                         user_id=farm.app.state.auth.find_user("admin")["id"])
        private = farm.app.state.agent_registry_keypair[0]
        token = mint_registry_token(record["canonical_id"], private, user_id="u", framework="taosmd")
        async with farm.bearer(token) as agent:
            assert (await agent.get("/api/updates/plan")).status_code == 200
            assert (await agent.post("/api/updates/plan", json={})).status_code == 403
        async with farm.bearer(token[:-6] + "AAAAAA") as forged:
            assert (await forged.get("/api/updates/plan")).status_code == 401


async def test_the_admin_tries_again(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one, two = await _failed_one(farm, repo)
        first = one.orders[0]["id"]
        got = await farm.client.post("/api/updates/plan/retry", json={})
        assert got.status_code == 200, got.text
        order = await one.order()
        assert order["id"] != first, "a second try is a new order"
        await one.take(order)
        await one.come_back(repo.target)
        await two.update_well()
        await farm.until_plan("done")


async def test_the_admin_leaves_one_out(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one, two = await _failed_one(farm, repo)
        device = (await farm.row("one"))["device"]
        got = await farm.client.post("/api/updates/plan/leave-out", json={"device": device})
        assert got.status_code == 200, got.text
        await two.update_well()
        plan = await farm.until_plan("done")
        assert {d["name"]: d["state"] for d in plan["devices"]}["one"] == "left out"
        assert len(one.orders) == 1


async def test_the_controller_cannot_be_left_out(farm_factory):
    async with farm_factory() as farm:
        one = await farm.worker("one")
        farm.apply_error = "no"
        await farm.press()
        row = await farm.until("controller", "failed")
        got = await farm.client.post("/api/updates/plan/leave-out", json={"device": row["device"]})
        assert got.status_code == 409, got.text
        assert await one.beat() is None


async def test_the_admin_stops_here(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        _one, two = await _failed_one(farm, repo)
        got = await farm.client.post("/api/updates/plan/stop", json={})
        assert got.status_code == 200, got.text
        assert (await farm.plan())["status"] == "stopped"
        await farm.restart()
        for _ in range(5):
            assert await two.beat() is None, "a stopped plan went on after a restart"
        again = await farm.press()      # control: a new one can be started
        assert again.json()["created"] is True


async def test_stopping_lets_the_device_in_hand_finish(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        one = await farm.worker("one", load=0.1)
        two = await farm.worker("two", load=0.9)
        await farm.press()
        order = await one.order()
        await one.take(order)
        got = await farm.client.post("/api/updates/plan/stop", json={})
        assert got.status_code == 200 and got.json()["plan"]["status"] == "running"
        await one.come_back(repo.target)
        plan = await farm.until_plan("stopped")
        states = {d["name"]: d["state"] for d in plan["devices"]}
        assert states["one"] == "done" and states["two"] == "waiting"
        assert await two.beat() is None


async def test_a_failure_tells_the_person_and_the_answer_retires_it(farm_factory, repo):
    async with farm_factory(current=True) as farm:
        await _failed_one(farm, repo)

        async def notices():
            rows = (await farm.client.get("/api/notifications")).json()
            rows = rows if isinstance(rows, list) else rows.get("notifications", rows.get("items", []))
            return [r for r in rows if r.get("source") == "updates.plan"]

        for _ in range(100):    # the row says "failed" a moment before the notice is written
            if await notices():
                break
            await asyncio.sleep(0.02)
        await farm.quiet()
        assert len(await notices()) == 1
        await farm.client.post("/api/updates/plan/stop", json={})
        assert await notices() == []


async def test_every_change_is_announced(farm_factory):
    async with farm_factory() as farm:
        heard = await farm.app.state.event_bus.subscribe("broadcast")
        await farm.press()
        await farm.until("controller", "updating")
        kinds = []
        while not heard.empty():
            kinds.append(heard.get_nowait().kind)
        assert "updates.plan.changed" in kinds


async def test_what_a_new_plan_would_do(farm_factory, repo):
    async with farm_factory() as farm:
        await farm.worker("one")
        got = (await farm.client.get("/api/updates/plan")).json()
        assert got["plan"] is None
        assert got["preview"]["target"]["commit"] == repo.target
        assert [(d["kind"], d["needed"]) for d in got["preview"]["devices"]] == [
            ("controller", True), ("worker", True)]
        assert farm.applied == [], "looking started something"


async def test_a_release_that_cannot_serve_old_workers_asks_first(farm_factory, repo):
    repo.commit_file("update-compat.json", json.dumps({"serves_previous_workers": False}))
    async with farm_factory() as farm:
        await farm.worker("one")
        got = await farm.press()
        assert got.status_code == 409 and got.json()["code"] == "old_workers_not_served"
        assert await farm.plan() is None
        agreed = await farm.press(accept_old_workers_not_served=True)
        assert agreed.status_code == 202, agreed.text


async def test_the_target_stays_what_it_was_at_the_start(farm_factory, repo):
    async with farm_factory() as farm:
        one = await farm.worker("one")
        await farm.press()
        await farm.until_installed()
        repo.commit("released meanwhile")
        await farm.restart()
        assert (await one.order())["commit"] == repo.target


@pytest.mark.parametrize("change", ["other controller", "other computer", "old copy"])
async def test_a_plan_from_a_restored_backup_does_not_go_on(farm_factory, repo, change):
    async with farm_factory() as farm:
        one = await farm.worker("one")
        await farm.press()
        await farm.until_installed()
        await farm.stop()
        import sqlite3

        db = sqlite3.connect(farm.data_dir / "cluster_updates.db")
        column, value = {"other controller": ("controller_id", "dl-0000000000000000"),
                         "other computer": ("machine", "another"),
                         "old copy": ("alive_at", 1.0)}[change]
        db.execute(f"UPDATE update_plans SET {column} = ?", (value,))
        db.commit()
        db.close()
        await farm.start()
        assert (await farm.until_plan("stopped"))["reason"]
        assert await one.beat() is None


async def test_a_data_folder_from_before_starts(farm_factory):
    async with farm_factory(real=True) as farm:
        await farm.stop()
        (farm.data_dir / "cluster_updates.db").unlink()
        await farm.start()
        assert (await farm.press()).status_code == 202
