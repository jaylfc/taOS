# ruff: noqa: F811 - pytest hands a fixture over by the name it was imported under
"""What the containers of a shared folder do when incus refuses, is silent, or answers late (tsk-22mzqu)."""
import asyncio

import pytest
from test_shared_folder_review_probes import A, dev, member_id, w  # noqa: F401
from test_shared_folder_containers_engine import _person, world  # noqa: F401
from tinyagentos.shared_folder_containers import ShareContainerError


def silent(w):
    """The daemon is down: every command fails, the devices stay as they are."""
    async def run(cmd, timeout=120):
        return 1, "Error: The incus daemon does not answer\n"
    w.engine._run = run


@pytest.mark.asyncio
async def test_a_silent_incus_is_never_called_removed(w):
    silent(w)
    r = await w.client.delete(f"/api/shared-folders/{w.f}/access/agent/{await member_id(w)}")
    assert r.status_code == 502, r.text
    w.engine._run = w.incus
    await w.engine.retry_failed()
    assert dev(w) is None


@pytest.mark.asyncio
async def test_a_detach_with_a_silent_incus_is_an_error(w):
    async def only_the_list_is_silent(cmd, timeout=120):
        if cmd[:4] == ["incus", "config", "device", "remove"]:
            silent(w)
            return 1, "Error: The incus daemon does not answer\n"
        return await w.incus(cmd, timeout)
    w.engine._run = only_the_list_is_silent
    with pytest.raises(ShareContainerError):
        await w.engine.detach(_person(w, "admin"), w.f, "alpha")
    w.engine._run = w.incus
    await w.engine.retry_failed()
    assert dev(w) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("call", ["bin", "owner", "rename"])
async def test_every_folder_change_says_when_the_containers_did_not_follow(w, call):
    w.incus.fail_remove = w.incus.fail_set = True
    base = f"/api/shared-folders/{w.f}"
    r = await {"bin": lambda: w.client.delete(base),
               "owner": lambda: w.client.put(base + "/owner", json={"username": "other"}),
               "rename": lambda: w.client.patch(base, json={"name": "papers"})}[call]()
    assert r.status_code == 502, r.text
    assert r.json()["still_attached"] == [A]
    w.incus.fail_remove = w.incus.fail_set = False
    await w.engine.retry_failed()
    assert dev(w) is None if call != "rename" else dev(w)["path"] == "/shared/papers"


@pytest.mark.asyncio
async def test_a_folder_given_back_is_not_taken_by_the_retry(w):
    w.incus.fail_remove = True
    with pytest.raises(ShareContainerError):
        await w.engine.detach(_person(w, "admin"), w.f, "alpha")
    w.incus.fail_remove = False
    await w.engine.attach(_person(w, "admin"), w.f, "alpha")
    await w.engine.retry_failed()
    assert dev(w) is not None


@pytest.mark.asyncio
async def test_a_refused_view_only_is_tried_again(w):
    w.incus.fail_set = True
    r = await w.client.post(f"/api/shared-folders/{w.f}/access",
                            json={"agent_name": "alpha", "permission": "view"})
    assert r.status_code == 502 and dev(w)["readonly"] is False
    w.incus.fail_set = False
    await w.engine.retry_failed()
    assert dev(w)["readonly"] is True
    assert not w.engine._retry


@pytest.mark.asyncio
async def test_the_first_retry_comes_soon_after_a_failure(w):
    job = asyncio.create_task(w.engine.retry_loop(delays=(0.05, 30)))
    await asyncio.sleep(0.05)      # the loop is idle when the failure comes
    w.incus.fail_remove = True
    await w.client.delete(f"/api/shared-folders/{w.f}")
    w.incus.fail_remove = False
    try:
        for _ in range(40):
            if dev(w) is None:
                break
            await asyncio.sleep(0.05)
        assert dev(w) is None
        assert not job.done()
    finally:
        job.cancel()


@pytest.mark.asyncio
async def test_privileged_through_a_profile_is_refused(w):
    w.incus.devices.clear()

    async def run(cmd, timeout=120):
        code, out = await w.incus(cmd, timeout)
        if cmd[:2] == ["incus", "list"]:
            import json
            rows = json.loads(out)
            for row in rows:
                row["expanded_config"] = {**row["config"], "security.privileged": "true"}
            out = json.dumps(rows)
        return code, out
    w.engine._run = run
    with pytest.raises(ShareContainerError, match="privileged"):
        await w.engine.attach(_person(w, "admin"), w.f, "alpha")


@pytest.mark.asyncio
async def test_a_moment_without_an_answer_takes_no_folder_away(w):
    """Unreadable while the rights are read, readable again right after: the device stays."""
    calls = 0

    async def run(cmd, timeout=120):
        nonlocal calls
        if cmd[:2] == ["incus", "list"]:
            calls += 1
            if calls == 1:
                return 1, "Error: busy\n"
        return await w.incus(cmd, timeout)
    w.engine._run = run
    await w.engine.reconcile_folder(w.f)
    assert dev(w) is not None


@pytest.mark.asyncio
async def test_a_computer_without_incus_shares_with_people_as_ever(client, app, monkeypatch):
    async def none(cmd, timeout=120):
        raise FileNotFoundError("incus")
    monkeypatch.setattr(app.state.share_containers, "_run", none)
    folder = (await client.post("/api/shared-folders", json={"name": "family"})).json()["id"]
    r = await client.patch(f"/api/shared-folders/{folder}", json={"name": "home"})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_an_agent_named_at_the_start_gets_the_folder_at_once(w):
    folder = await w.folder("start", agents=["alpha"])
    assert w.incus.device(A, f"nas-{folder}") is not None


@pytest.mark.asyncio
async def test_a_folder_on_another_drive_still_lets_go_of_a_removed_agent(w, tmp_path):
    manager = w.app.state.shared_folders
    own = manager.storage_dir / (await manager.get(w.f))["disk_dir"]
    own.rmdir()
    own.symlink_to(tmp_path)
    r = await w.client.delete(f"/api/shared-folders/{w.f}/access/agent/{await member_id(w)}")
    assert r.status_code == 200, r.text
    assert dev(w) is None and not w.engine._retry


@pytest.mark.asyncio
async def test_the_member_list_says_that_the_folder_is_on_another_drive(w, tmp_path):
    manager = w.app.state.shared_folders
    own = manager.storage_dir / (await manager.get(w.f))["disk_dir"]
    own.rmdir()
    own.symlink_to(tmp_path)
    r = await w.client.post(f"/api/shared-folders/{w.f}/access",
                            json={"agent_name": "alpha", "permission": "view"})
    assert r.status_code == 200, r.text
    rows = (await w.client.get(f"/api/shared-folders/{w.f}/access")).json()["members"]
    row = next(m for m in rows if m["member_type"] == "agent")
    assert row["attached"] is False and "another drive" in row["not_attached_because"]


@pytest.mark.asyncio
async def test_a_registry_that_has_not_started_takes_no_folder_away(w, monkeypatch):
    async def not_started(_id):
        raise RuntimeError("registry not started")
    monkeypatch.setattr(w.app.state.agent_registry, "get", not_started)
    done = await w.engine.reconcile_folder(w.f)
    assert dev(w) is not None and done[0]["status"] == "failed"
