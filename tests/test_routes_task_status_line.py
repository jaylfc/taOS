"""POST /api/projects/{pid}/tasks/{tid}/status-line: who may set it and what goes out."""
from __future__ import annotations

import pytest

from test_routes_projects_agent_tasks import (  # noqa: F401 - ctx is a fixture
    _bare,
    _hdr,
    _mint_agent,
    _new_project,
    _new_task,
    ctx,
)


async def _held_card(ctx, slug="alpha"):  # noqa: F811
    pid = await _new_project(ctx, slug)
    tid = await _new_task(ctx, pid)
    cid, token = await _mint_agent(ctx, pid)
    async with _bare(ctx.app) as bare:
        resp = await bare.post(
            f"/api/projects/{pid}/tasks/{tid}/claim", json={"claimer_id": cid}, headers=_hdr(token)
        )
    assert resp.status_code == 200, resp.text
    return pid, tid, cid, token


def _url(pid, tid):
    return f"/api/projects/{pid}/tasks/{tid}/status-line"


def _later(monkeypatch, seconds):
    import time

    from tinyagentos.projects import task_status_line

    monkeypatch.setattr(task_status_line, "_now", lambda: time.time() + seconds)


@pytest.mark.asyncio
async def test_the_holder_sets_it_and_every_answer_carries_it(ctx):  # noqa: F811
    pid, tid, _cid, token = await _held_card(ctx)
    async with _bare(ctx.app) as bare:
        resp = await bare.post(_url(pid, tid), json={"note": " Writing the form "}, headers=_hdr(token))
        assert resp.status_code == 200, resp.text
        assert resp.json()["status_note"] == "Writing the form"
        one = (await bare.get(f"/api/projects/{pid}/tasks/{tid}", headers=_hdr(token))).json()
        listed = (await bare.get(f"/api/projects/{pid}/tasks", headers=_hdr(token))).json()
    assert one["status_note"] == "Writing the form" and one["status_note_at"] > 0
    assert listed["items"][0]["status_note"] == "Writing the form"


@pytest.mark.asyncio
async def test_the_owner_may_set_and_clear_it(ctx, monkeypatch):  # noqa: F811
    pid, tid, _cid, _token = await _held_card(ctx)
    resp = await ctx.client.post(_url(pid, tid), json={"note": "Waiting for the price"})
    assert resp.status_code == 200, resp.text
    _later(monkeypatch, 11)
    resp = await ctx.client.post(_url(pid, tid), json={"note": "  "})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status_note"] == ""


@pytest.mark.asyncio
async def test_another_agent_is_refused_even_as_lead(ctx):  # noqa: F811
    pid, tid, _cid, _token = await _held_card(ctx)
    other, other_token = await _mint_agent(ctx, pid, handle="@other")
    await ctx.app.state.project_store.add_member(pid, other, "native")
    await ctx.app.state.project_store.set_lead(pid, other)
    async with _bare(ctx.app) as bare:
        resp = await bare.post(_url(pid, tid), json={"note": "mine now"}, headers=_hdr(other_token))
    assert resp.status_code == 403, resp.text
    assert (await ctx.app.state.project_task_store.get_task(tid))["status_note"] == ""


@pytest.mark.asyncio
async def test_read_only_and_other_project_tokens_are_refused(ctx):  # noqa: F811
    pid, tid, _cid, _token = await _held_card(ctx)
    _reader, read_token = await _mint_agent(ctx, pid, scopes=("project_tasks_read",), handle="@r")
    beta = await _new_project(ctx, "beta")
    _far, far_token = await _mint_agent(ctx, beta, handle="@far")
    async with _bare(ctx.app) as bare:
        read = await bare.post(_url(pid, tid), json={"note": "x"}, headers=_hdr(read_token))
        far = await bare.post(_url(pid, tid), json={"note": "x"}, headers=_hdr(far_token))
        nobody = await bare.post(_url(pid, tid), json={"note": "x"})
    assert read.status_code == 403, read.text
    assert far.status_code == 404, far.text
    assert nobody.status_code == 401, nobody.text


@pytest.mark.asyncio
async def test_a_long_line_is_refused_with_a_plain_sentence(ctx):  # noqa: F811
    pid, tid, _cid, token = await _held_card(ctx)
    async with _bare(ctx.app) as bare:
        long = await bare.post(_url(pid, tid), json={"note": "x" * 121}, headers=_hdr(token))
        fits = await bare.post(_url(pid, tid), json={"note": "  " + "x" * 120 + "  "}, headers=_hdr(token))
    assert long.status_code == 422, long.text
    assert long.json()["error"] == "The status line can be at most 120 characters long."
    assert fits.status_code == 200, fits.text


@pytest.mark.asyncio
async def test_too_many_changes_get_429(ctx):  # noqa: F811
    pid, tid, _cid, token = await _held_card(ctx)
    async with _bare(ctx.app) as bare:
        await bare.post(_url(pid, tid), json={"note": "one"}, headers=_hdr(token))
        resp = await bare.post(_url(pid, tid), json={"note": "two"}, headers=_hdr(token))
    assert resp.status_code == 429, resp.text
    assert "10 seconds" in resp.json()["error"]


@pytest.mark.asyncio
async def test_the_event_and_the_audit_log_carry_it(ctx):  # noqa: F811
    pid, tid, cid, token = await _held_card(ctx)
    queue = await ctx.app.state.project_event_broker.subscribe(pid)
    async with _bare(ctx.app) as bare:
        await bare.post(_url(pid, tid), json={"note": "Writing"}, headers=_hdr(token))
    while True:
        event = queue.get_nowait()
        if event.kind == "task.updated":
            break
    assert event.payload["id"] == tid
    assert event.payload["patch"]["status_note"] == "Writing"
    assert event.payload["patch"]["status_note_at"] > 0
    history = await ctx.app.state.board_audit.history(tid)
    assert [(h["actor"], h["to_status"]) for h in history if h["event"] == "task.status_note"] == [
        (cid, "claimed")
    ]
