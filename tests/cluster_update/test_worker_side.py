"""What a worker does with an order: the exact commit, once, and an answer that lasts."""
from __future__ import annotations

import json

import pytest

import tinyagentos.worker.self_update as su
from tinyagentos.worker.agent import WorkerAgent

pytestmark = pytest.mark.asyncio

ID = "p1:one:1"


class _Response:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


@pytest.fixture
def agent(tmp_path, monkeypatch):
    """The real agent; only the HTTP call to the controller is played."""
    from tinyagentos.worker import pairing

    monkeypatch.setattr(pairing, "load_signing_key", lambda _d: b"k" * 32)
    made = WorkerAgent("http://controller.invalid:1", name="one", state_dir=tmp_path)
    monkeypatch.setattr(made, "detect_backends", lambda: _nothing())
    made.sent, made.answer = [], {"generation": 1}

    class Client:
        def __init__(self, **_k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_a): return False
        async def post(self, _url, content=None, headers=None):
            made.sent.append(json.loads(content))
            return _Response(made.answer)

    monkeypatch.setattr("tinyagentos.worker.agent.httpx.AsyncClient", Client)
    return made


async def _nothing():
    return []


def _order(commit: str, ident: str = ID) -> dict:
    return {"id": ident, "commit": commit, "branch": "master"}


async def test_the_order_in_the_heartbeat_starts_one_update(agent, monkeypatch):
    ran = []

    async def update(**kw):
        ran.append(kw)
        return {"ok": False, "error": "pull failed"}

    monkeypatch.setattr(su, "run_full_update", update)
    agent.answer = {"generation": 1, "update_request": _order("a" * 40)}
    assert await agent.heartbeat() == 200
    assert await agent._check_update_trigger() is True
    assert ran[0]["commit"] == "a" * 40 and ran[0]["graceful"] is False
    # the controller repeats itself until it hears back: that is not a second order
    await agent.heartbeat()
    assert await agent._check_update_trigger() is False
    assert len(ran) == 1
    said = agent.sent[-1]["update_state"]["request"]
    assert (said["id"], said["state"]) == (ID, "failed") and "pull failed" in said["reason"]
    # control: a new order is carried out
    agent.answer = {"generation": 1, "update_request": _order("a" * 40, "p1:one:2")}
    await agent.heartbeat()
    assert await agent._check_update_trigger() is True


@pytest.mark.parametrize("bad", [
    {"commit": "--upload-pack=x"}, {"commit": "a" * 39}, {"branch": "-x"}, {"branch": "a:b"},
    {"id": ""}, {"id": 5}, {"commit": None}])
async def test_a_bad_order_is_not_taken(agent, tmp_path, bad):
    agent.answer = {"generation": 1, "update_request": {**_order("a" * 40), **bad}}
    assert await agent.heartbeat() == 200
    assert not (tmp_path / "update-trigger.json").exists()
    agent.answer = {"generation": 1, "update_request": _order("a" * 40)}   # control
    await agent.heartbeat()
    assert (tmp_path / "update-trigger.json").exists()


async def test_every_heartbeat_says_which_version_runs(agent):
    await agent.heartbeat()
    state = agent.sent[-1]["update_state"]
    assert set(state) >= {"commit", "boot", "machine", "request"}
    assert state["request"] is None and state["boot"]


async def test_exactly_the_commit_is_checked_out(repo, monkeypatch):
    """Not the newest of the branch, which moved on meanwhile."""
    newest = repo.commit("newest")
    monkeypatch.setattr(su, "_repo_dir", lambda: repo.checkout)
    done = await su.pull_update("master", repo.target)
    assert done["ok"], done
    assert repo.head() == repo.target != newest


async def test_a_worker_never_goes_backwards(repo, monkeypatch):
    monkeypatch.setattr(su, "_repo_dir", lambda: repo.checkout)
    back = await su.pull_update("master", repo.old)
    assert back["ok"] is False and repo.head() == repo.running
    assert (await su.pull_update("master", repo.target))["ok"]   # control


async def _after_restart(agent, tmp_path, monkeypatch, healthy: bool):
    from tinyagentos.worker import update_requests

    update_requests.accept(tmp_path, _order("b" * 40))
    (tmp_path / "update-trigger.json").unlink()
    su._write_update_marker(tmp_path, "tag", "a" * 40, "b" * 40)

    async def head():
        return "b" * 40

    async def health():
        return {"ok": healthy, "output": "no heartbeat"}

    async def back(_tag=None):
        # the helper restarts the worker here: whatever is not written yet is lost
        assert update_requests.report(tmp_path)["request"]["state"] == "rollback"
        return {"ok": True}

    async def no_answer(**_k):
        return 0

    for name, fake in (("_current_head_sha", head), ("run_health_check", health),
                       ("rollback_to_checkpoint", back), ("signal_update_outcome", no_answer)):
        monkeypatch.setattr(su, name, fake)
    monkeypatch.setattr(su, "POST_RESTART_GRACE_PERIOD", 0)
    await su.post_update_startup("http://controller.invalid:1", agent, tmp_path)
    return update_requests.report(tmp_path)["request"]


async def test_the_answer_survives_a_lost_report(agent, tmp_path, monkeypatch):
    said = await _after_restart(agent, tmp_path, monkeypatch, healthy=True)
    assert (said["id"], said["state"]) == (ID, "success")


async def test_a_rollback_is_written_down_before_it_happens(agent, tmp_path, monkeypatch):
    said = await _after_restart(agent, tmp_path, monkeypatch, healthy=False)
    assert said["state"] == "rollback" and "no heartbeat" in said["reason"]
