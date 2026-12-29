"""project_tasks_read: a READ-ONLY grant on one project's board.

project_tasks also lets an agent claim, close and comment, so an agent that only
needs to look (an auditor checking whether a finding is already carded) had no
least-privilege option. These tests pin both halves: every read route opens, and
every write route, including the ones project_tasks allows, stays shut.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from test_routes_projects_agent_tasks import (  # noqa: F401 - ctx is a fixture
    _bare,
    _hdr,
    _mint_agent,
    _new_project,
    _new_task,
    ctx,
)
from tinyagentos.delegation_handler import (
    _validate_delegation_envelope_body,
    complete_delegation_approval,
)
from tinyagentos.routes.agent_auth_requests import _PROJECT_SCOPES, VALID_SCOPES
from tinyagentos.routes.agent_registry import _ALLOWED_SCOPES

READ = ("project_tasks_read",)


def _read_paths(pid, tid):
    return [
        f"/api/projects/{pid}/tasks",
        f"/api/projects/{pid}/tasks/ready",
        f"/api/projects/{pid}/tasks/{tid}",
        f"/api/projects/{pid}/tasks/{tid}/comments",
        f"/api/projects/{pid}/tasks/{tid}/checklist-items",
        f"/api/projects/tasks/{tid}/context",
    ]


def test_scope_is_grantable_and_project_bound():
    assert "project_tasks_read" in VALID_SCOPES
    assert "project_tasks_read" in _PROJECT_SCOPES
    assert "project_tasks_read" in _ALLOWED_SCOPES


@pytest.mark.asyncio
async def test_reads_every_board_read_route(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    tid = await _new_task(ctx, pid)
    _cid, token = await _mint_agent(ctx, pid, scopes=READ)
    async with _bare(ctx.app) as bare:
        got = {p: (await bare.get(p, headers=_hdr(token))).status_code for p in _read_paths(pid, tid)}
        listed = await bare.get(f"/api/projects/{pid}/tasks", headers=_hdr(token))
    assert set(got.values()) == {200}, got
    assert [t["id"] for t in listed.json()["items"]] == [tid]


@pytest.mark.asyncio
async def test_cannot_write_anything(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    tid = await _new_task(ctx, pid)
    cid, token = await _mint_agent(ctx, pid, scopes=READ)
    base = f"/api/projects/{pid}/tasks"
    writes = [
        ("POST", base, {"title": "x"}),
        ("PATCH", f"{base}/{tid}", {"title": "x"}),
        ("POST", f"{base}/{tid}/claim", {"claimer_id": cid}),
        ("POST", f"{base}/{tid}/release", {"releaser_id": cid}),
        ("POST", f"{base}/{tid}/close", {"closed_by": cid}),
        ("POST", f"{base}/{tid}/reopen", {"reopened_by": cid}),
        ("POST", f"{base}/{tid}/status-line", {"note": "x"}),
        ("POST", f"{base}/{tid}/to-check", {}),
        ("POST", f"{base}/{tid}/send-back", {"comment": "x"}),
        ("POST", f"{base}/{tid}/comments", {"body": "x"}),
        ("POST", f"{base}/{tid}/checklist-items", {"text": "x"}),
        ("POST", f"{base}/{tid}/claimable", {"claimable": True}),
        ("POST", f"{base}/{tid}/unquarantine", {}),
    ]
    # Even when it is the project's lead, so the lead-only routes are refused
    # for the missing scope and not merely for not being the lead.
    pstore = ctx.app.state.project_store
    await pstore.add_member(project_id=pid, member_id=cid, member_kind="native", role="lead")
    await pstore.set_lead(pid, cid)
    before = (await ctx.client.get(f"{base}/{tid}")).json()
    async with _bare(ctx.app) as bare:
        got = {
            (m, p): (await bare.request(m, p, json=b, headers=_hdr(token))).status_code
            for m, p, b in writes
        }
    assert set(got.values()) == {403}, got
    assert (await ctx.client.get(f"{base}/{tid}")).json() == before
    assert (await ctx.client.get(f"{base}/{tid}/comments")).json()["items"] == []


@pytest.mark.asyncio
async def test_other_project_is_hidden(ctx):  # noqa: F811
    mine = await _new_project(ctx, "alpha")
    other = await _new_project(ctx, "beta")
    tid = await _new_task(ctx, other)
    _cid, token = await _mint_agent(ctx, mine, scopes=READ)
    async with _bare(ctx.app) as bare:
        got = {p: (await bare.get(p, headers=_hdr(token))).status_code for p in _read_paths(other, tid)}
    assert set(got.values()) == {404}, got


@pytest.mark.asyncio
async def test_expired_read_grant_is_refused(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    cid, token = await _mint_agent(ctx, pid, scopes=())
    await ctx.app.state.agent_grants.add_grant(
        cid, "project_tasks_read", project_id=pid, expires_at="2020-01-01T00:00:00+00:00"
    )
    async with _bare(ctx.app) as bare:
        resp = await bare.get(f"/api/projects/{pid}/tasks", headers=_hdr(token))
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_mixed_grants_stay_on_their_own_project(ctx):  # noqa: F811
    """Worker on A, reader on B: B is readable but never writable, and the
    aggregate returns both boards and not a third one."""
    a = await _new_project(ctx, "alpha")
    b = await _new_project(ctx, "beta")
    c = await _new_project(ctx, "gamma")
    tb = await _new_task(ctx, b)
    cid, token = await _mint_agent(ctx, a, scopes=("project_tasks",))
    await ctx.app.state.agent_grants.add_grant(cid, "project_tasks_read", project_id=b)
    async with _bare(ctx.app) as bare:
        read_b = await bare.get(f"/api/projects/{b}/tasks", headers=_hdr(token))
        claim_b = await bare.post(
            f"/api/projects/{b}/tasks/{tb}/claim", json={"claimer_id": cid}, headers=_hdr(token)
        )
        agg = await bare.get("/api/projects/tasks/aggregate", headers=_hdr(token))
    assert read_b.status_code == 200, read_b.text
    assert claim_b.status_code == 404
    ids = {i["project_id"] for i in agg.json()["items"]}
    assert ids == {a, b} and c not in ids


@pytest.mark.asyncio
async def test_invite_without_a_project_drops_every_project_permission(client, app):
    """Kept on such an invite, a project-bound permission makes redeeming it fail."""
    resp = await client.post(
        "/api/agents/invites",
        json={
            "scopes": ["a2a_send", *sorted(_PROJECT_SCOPES)],
            "approval_mode": "auto",
            "check_interval_secs": 1800,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["scopes"] == ["a2a_send"]


@pytest.mark.asyncio
async def test_project_invite_cannot_be_read_only(ctx):  # noqa: F811
    """Redeeming adds project_tasks, so a read-only invite would silently give write access."""
    pid = await _new_project(ctx, "alpha")
    refused = await ctx.client.post(f"/api/projects/{pid}/invites", json={"scopes": ["project_tasks_read"]})
    both = await ctx.client.post(
        f"/api/projects/{pid}/invites", json={"scopes": ["project_tasks", "project_tasks_read"]}
    )
    assert refused.status_code == 400 and "read only" in refused.json()["error"], refused.text
    assert both.status_code == 200, both.text


@pytest.mark.asyncio
async def test_delegated_invite_cannot_be_read_only():
    """The Decisions card would show read only, but redeeming gives write access."""
    asked = {"agent_slug": "helper", "display_name": "Helper", "project_id": "p1"}
    ok, why, _ = _validate_delegation_envelope_body({**asked, "requested_scopes": list(READ)})
    assert not ok and "read only" in why
    ok, why, _ = _validate_delegation_envelope_body(
        {**asked, "requested_scopes": ["project_tasks", *READ]}
    )
    assert ok, why

    # A card stored before the check existed is refused when it is approved.
    invites = SimpleNamespace(mint=AsyncMock())
    projects = SimpleNamespace(is_project_member=AsyncMock(return_value=True))
    state = SimpleNamespace(project_store=projects, project_invites=invites)
    result = await complete_delegation_approval(
        SimpleNamespace(app=SimpleNamespace(state=state)),
        decision_metadata={**asked, "contact_id": "c1", "elevated_scopes": list(READ)},
    )
    assert result["status"] == "error" and "read only" in result["error"]
    invites.mint.assert_not_awaited()
