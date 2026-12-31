# ruff: noqa: F811 - pytest hands a fixture over by the name it was imported under
"""When an agent may no longer reach a folder, its container must not either, and never another agent's (tsk-22mzqu)."""
import asyncio

import pytest
from shared_folders_world import add_agent
from test_shared_folder_containers_engine import _person, world  # noqa: F401
from test_shared_folder_review_probes import A, dev, member_id, w  # noqa: F401
from tinyagentos.shared_folder_containers import ShareContainerError


async def row_of(w, folder):
    rows = (await w.client.get(f"/api/shared-folders/{folder}/access")).json()["members"]
    return next(r for r in rows if r["member_type"] == "agent")


# -- the agent's own access ends ------------------------------------------

@pytest.mark.asyncio
async def test_a_suspended_agent_loses_the_folder_and_gets_it_back(w):
    agent = await member_id(w)
    r = await w.client.post(f"/api/agents/registry/{agent}/suspend")
    assert r.status_code == 200, r.text
    assert dev(w) is None
    r = await w.client.post(f"/api/agents/registry/{agent}/reactivate")
    assert r.status_code == 200, r.text
    assert dev(w) is not None


@pytest.mark.asyncio
async def test_a_revoked_agent_loses_the_folder(w):
    r = await w.client.delete(f"/api/agents/registry/{await member_id(w)}")
    assert r.status_code == 200 and "shared_folders" not in r.json(), r.text
    assert dev(w) is None


@pytest.mark.asyncio
async def test_a_revoke_says_when_the_folder_is_still_there_and_tries_again(w):
    agent = await member_id(w)
    w.incus.fail_remove = True
    r = await w.client.delete(f"/api/agents/registry/{agent}")
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert "tries again" in r.json()["shared_folders"]
    row = await row_of(w, w.f)
    assert row["attached"] is True and row["not_attached_because"]
    w.incus.fail_remove = False
    await w.engine.retry_failed()
    assert dev(w) is None


# -- a command that gets no answer ----------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("error", [asyncio.TimeoutError(), OSError("no more files")])
@pytest.mark.parametrize("verb", ["remove", "set"])
async def test_a_command_without_an_answer_is_tried_again(w, verb, error):
    async def run(cmd, timeout=120):
        if cmd[:4] == ["incus", "config", "device", verb]:
            raise error
        return await w.incus(cmd, timeout)
    w.engine._run = run
    url = f"/api/shared-folders/{w.f}/access"
    if verb == "remove":
        r = await w.client.delete(f"{url}/agent/{await member_id(w)}")
    else:
        r = await w.client.post(url, json={"agent_name": "alpha", "permission": "view"})
    assert r.status_code == 502 and r.json()["still_attached"] == [A], r.text
    assert w.engine._retry == {w.f}
    w.engine._run = w.incus
    await w.engine.retry_failed()
    assert dev(w) is None if verb == "remove" else dev(w)["readonly"] is True


# -- never the container of another agent ---------------------------------

@pytest.mark.asyncio
async def test_a_renamed_agent_never_gets_another_persons_container(world):
    """Its display name is the other agent's name; the folder must not go there."""
    admin = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", world.other_id)
    mine = await add_agent(world.app, "mine", admin)
    world.app.state.config.agents = [a for a in world.app.state.config.agents if a["name"] != "mine"]
    world.app.state.share_containers = world.engine
    r = await world.client.patch(f"/api/agents/registry/{mine}", json={"display_name": "alpha"})
    assert r.status_code == 200, r.text
    folder = (await world.client.post("/api/shared-folders", json={"name": "docs"})).json()["id"]
    await world.client.post(f"/api/shared-folders/{folder}/access",
                            json={"member_type": "agent", "member_id": mine, "permission": "change"})
    with pytest.raises(ShareContainerError, match="no container"):
        await world.engine.attach(_person(world, "admin"), folder, mine)
    assert world.incus.device(A, f"nas-{folder}") is None


@pytest.mark.asyncio
async def test_an_old_style_name_that_two_agents_can_mean_is_refused(world):
    """`agent-alpha` made the old way is taos-agent-alpha, and so is `alpha`."""
    admin = world.app.state.auth.find_user("admin")["id"]
    await world.agent("agent-alpha", admin)
    await world.agent("alpha", world.other_id)
    world.app.state.share_containers = world.engine
    folder = await world.folder("docs", agents=["agent-alpha"])
    assert world.incus.device(A, f"nas-{folder}") is None
    assert "more than one agent" in (await row_of(world, folder))["not_attached_because"]


@pytest.mark.asyncio
async def test_an_agent_with_its_own_container_does_not_block_a_similar_name(world):
    admin = world.app.state.auth.find_user("admin")["id"]
    world.incus.instances["taos-agent-agent-alpha"] = "default"
    world.incus.idmap["taos-agent-agent-alpha"] = world.incus.idmap[A]
    await world.agent("agent-alpha", admin)
    await world.agent("alpha", admin)
    world.app.state.share_containers = world.engine
    folder = await world.folder("docs", agents=["alpha"])
    assert world.incus.device(A, f"nas-{folder}") is not None


# -- what is said ----------------------------------------------------------

@pytest.mark.asyncio
async def test_a_new_folder_that_did_not_reach_its_agent_says_so(w):
    async def run(cmd, timeout=120):
        if cmd[:4] == ["incus", "config", "device", "add"]:
            return 1, "Error: not allowed in this project\n"
        return await w.incus(cmd, timeout)
    w.engine._run = run
    r = await w.client.post("/api/shared-folders", json={"name": "fresh", "agents": ["alpha"]})
    assert r.status_code == 502 and "not allowed" in r.json()["reasons"][0], r.text
    folder = r.json()["id"]
    w.engine._run = w.incus
    await w.engine.retry_failed()
    assert w.incus.device(A, f"nas-{folder}") is not None


@pytest.mark.asyncio
async def test_a_failed_take_out_is_shown_as_still_there(w):
    w.incus.fail_remove = True
    with pytest.raises(ShareContainerError):
        await w.engine.detach(_person(w, "admin"), w.f, "alpha")
    row = await row_of(w, w.f)
    assert row["attached"] is True and "taken out by hand" in row["not_attached_because"]


@pytest.mark.asyncio
async def test_a_refused_view_only_is_shown(w):
    w.incus.fail_set = True
    await w.client.post(f"/api/shared-folders/{w.f}/access",
                        json={"agent_name": "alpha", "permission": "view"})
    row = await row_of(w, w.f)
    assert row["attached"] is True and "busy" in row["not_attached_because"]
    w.incus.fail_set = False
    await w.engine.retry_failed()
    assert (await row_of(w, w.f))["not_attached_because"] is None
