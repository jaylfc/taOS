"""Per-person agent view: shown name, colour, labels, groups, order, hidden.

Only a person session or the host's own token may call it. A registry token,
a device token, a per-agent local token and the built-in agent are refused
with 401 or 403. Every query filters by the caller's user_id. The set of
agents a person may touch comes from ``get_agent_directory``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.agent_view_schema import MAX_SHOWN_NAME, StaleRevision, ViewNotFound
from tinyagentos.auth_context import CurrentUser
from tinyagentos.routes.agent_view_auth import (
    _clean_colour_or_400,
    _clean_or_400,
    _directory_with_status,
    _get_store,
    _owner,
    _person,
    _publish_changed,
    _write,
)
from tinyagentos.routes.agent_view_groups import router as groups_router

router = APIRouter()
router.include_router(groups_router)


class LayoutGroup(BaseModel):
    id: int
    agents: list[str]


class AgentPatch(BaseModel):
    shown_name: str | None = None
    colour: str | None = None
    labels: list[int] | None = None
    hidden: bool | None = None


class LayoutIn(BaseModel):
    revision: int
    groups: list[LayoutGroup] = Field(default_factory=list)
    ungrouped: list[str] = Field(default_factory=list)


def _own_name(base: dict, agent_id: str) -> str:
    return base.get("display_name") or base.get("handle") or agent_id


def _agent_row(agent_id: str, base: dict, row: dict | None, labels: list[int]) -> dict:
    own = _own_name(base, agent_id)
    stored = ""
    if row is not None and row.get("shown_name"):
        stored = str(row["shown_name"]).strip()
    renamed = bool(stored)
    return {
        "agent_id": agent_id,
        "shown_name": stored if renamed else own,
        "own_name": own,
        "renamed": renamed,
        "colour": ((row or {}).get("colour") or ""),
        "labels": labels,
        "group_id": row["group_id"] if row is not None else None,
        "position": row["position"] if row is not None else None,
        "hidden": bool(row["hidden"]) if row is not None else False,
    }


def _sort_key(agent: dict) -> tuple:
    # An agent that was never arranged (no position, also when it was renamed or
    # coloured) sorts after the arranged ones of its section. Equal positions
    # then break by the shown name, then id, so the order never jumps.
    shown = agent.get("shown_name") or ""
    position = agent["position"]
    return (position is None, position or 0, shown.casefold(), agent["agent_id"])


@router.get("/api/agents/view")
async def get_agent_view(request: Request, user: CurrentUser = Depends(_person)):
    """Return this person's view: agents, groups and labels."""
    user_id = await _owner(request, user)
    store = _get_store(request)
    by_id, visible, incomplete = await _directory_with_status(request, user)
    view = await store.snapshot(user_id, sorted(visible))
    rows = {row["agent_id"]: row for row in view["rows"]}
    groups = view["groups"]
    groups.sort(key=lambda group: (group["position"], group["id"]))
    labels_by_agent = view["agent_labels"]
    group_ids = {group["id"] for group in groups}

    agents = []
    for cid in visible:
        base = by_id.get(cid)
        if base is None:
            continue
        agents.append(_agent_row(cid, base, rows.get(cid), labels_by_agent.get(cid, [])))

    by_group: dict[int, list[dict]] = {group["id"]: [] for group in groups}
    loose: list[dict] = []
    for agent in agents:
        gid = agent["group_id"]
        if gid is not None and gid in group_ids:
            by_group[gid].append(agent)
        else:
            loose.append(agent)

    ordered: list[dict] = []
    for group in groups:
        section = by_group[group["id"]]
        section.sort(key=_sort_key)
        ordered.extend(section)
    loose.sort(key=_sort_key)
    ordered.extend(loose)
    return {
        "revision": view["revision"],
        "agents": ordered,
        "groups": groups,
        "labels": view["labels"],
        "incomplete": incomplete,
    }


@router.patch("/api/agents/view/agents/{agent_id}")
async def patch_agent(
    request: Request, agent_id: str, body: AgentPatch, user: CurrentUser = Depends(_person),
):
    """Rename (shown_name), colour, hide/show, or set one agent's labels."""
    user_id = await _owner(request, user)
    by_id, visible, incomplete = await _directory_with_status(request, user)
    if agent_id not in visible or agent_id not in by_id:
        if incomplete:
            raise HTTPException(
                status_code=503,
                detail="agent list is incomplete; try again",
            )
        raise HTTPException(status_code=404, detail="not found")
    fields: dict = {}
    if body.shown_name is not None:
        cleaned = _clean_or_400(body.shown_name, MAX_SHOWN_NAME, "shown_name")
        # Empty, or only spaces, is the same as clearing the name.
        fields["shown_name"] = cleaned or None
    if body.colour is not None:
        fields["colour"] = _clean_colour_or_400(body.colour)
    if body.hidden is not None:
        fields["hidden"] = 1 if body.hidden else 0
    if not fields and body.labels is None:
        return await get_agent_view(request, user)
    revision = await _write(
        _get_store(request).patch_agent(user_id, agent_id, fields, body.labels)
    )
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


@router.put("/api/agents/view/layout")
async def put_layout(request: Request, body: LayoutIn, user: CurrentUser = Depends(_person)):
    """Place every named agent in one transaction.

    The revision, and whether each group belongs to this person, are checked
    inside that transaction. A stale revision is 409 with the current view.
    """
    user_id = await _owner(request, user)
    store = _get_store(request)
    group_agents: dict[int, list[str]] = {}
    seen_groups: set[int] = set()
    ordered: list[str] = []
    for group in body.groups:
        if group.id in seen_groups:
            raise HTTPException(status_code=400, detail="duplicate group id in layout")
        seen_groups.add(group.id)
        if len(set(group.agents)) != len(group.agents):
            raise HTTPException(status_code=400, detail="duplicate agent in a group")
        group_agents[group.id] = list(group.agents)
        ordered.extend(group.agents)
    ordered.extend(body.ungrouped)
    if len(set(ordered)) != len(ordered):
        raise HTTPException(status_code=400, detail="agent named more than once")
    _by_id, visible, incomplete = await _directory_with_status(request, user)
    if incomplete:
        raise HTTPException(
            status_code=503,
            detail="agent list is incomplete; try again before saving layout",
        )
    if any(agent_id not in visible for agent_id in ordered):
        raise HTTPException(status_code=400, detail="unknown agent")
    try:
        revision = await store.apply_layout(user_id, ordered, group_agents, body.revision)
    except StaleRevision:
        current = await get_agent_view(request, user)
        return JSONResponse({"error": "stale revision", "current": current}, status_code=409)
    except ViewNotFound as exc:
        raise HTTPException(status_code=404, detail="group not found") from exc
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)
