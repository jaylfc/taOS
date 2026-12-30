"""A saved change is answered as saved, also when the check of its question
that follows cannot run (tsk-2g3oow)."""
from __future__ import annotations

import pytest

from tinyagentos.todo import agent_list_questions


@pytest.mark.asyncio
async def test_a_failed_check_of_the_question_does_not_hide_the_saved_change(env, monkeypatch, caplog):
    client, cid = env["a"], env["cid_a"]
    question = (await env["app"].state.decision_store.create(
        from_agent="agent-a", question="q", type="free_text",
        user_id=env["owner_user"]["id"]))["id"]
    item = (await client.post(f"/api/agents/{cid}/list/items", json={"text": "t"})).json()

    async def broken(*_args):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(agent_list_questions, "question_owned_by_agent", broken)
    resp = await client.patch(f"/api/agents/{cid}/list/items/{item['id']}", json={
        "base_version": item["version"], "state": "asks", "question_id": question})

    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "asks"
    assert resp.json() == await env["store"].get_item(item["id"])
    assert "could not check its question" in caplog.text
