"""Per-person agent view: shown name, colour, labels, groups, order, hidden.

Owner-session only. A registry agent token, a device token and the per-agent
local token are all refused 403, because this is a person's private view of
their agents, never an agent's own action.

Every query filters by the caller's user_id. The set of agents a person may
touch comes from ``get_agent_directory``'s visibility rule, reused verbatim
here rather than re-written.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.agent_view_schema import (
    AgentViewError,
    clean_text,
)
from tinyagentos.auth_context import CurrentUser

router = APIRouter()


from tinyagentos.routes.agent_view_auth import (  # noqa: E402
    _directory,
    _get_store,
    _owner,
    _person,
    _publish_changed,
    _require_visible,
    _visible_agent_ids,
    _write,
    _clean_or_400,
    _clean_colour_or_400,
)


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------


class LayoutGroup(BaseModel):
    id: int
    agents: list[str]


class LayoutEntry(BaseModel):
    group_id: int
    position: int


class AgentPatch(BaseModel):
    shown_name: str | None = None
    colour: str | None = None
    labels: list[int] | None = None
    hidden: bool | None = None


class LayoutIn(BaseModel):
    revision: int
    groups: list[LayoutGroup] = Field(default_factory=list)
    ungrouped: list[str] = Field(default_factory=list)


class GroupIn(BaseModel):
    name: str
    colour: str | None = None
    agents: list[str] = Field(default_factory=list)


class GroupPatch(BaseModel):
    name: str | None = None
    colour: str | None = None
    collapsed: bool | None = None


class LabelIn(BaseModel):
    text: str
    colour: str | None = None


class LabelPatch(BaseModel):
    text: str | None = None
    colour: str | None = None


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


@router.get("/api/agents/view")
async def get_agent_view(
    request: Request,
    user: CurrentUser = Depends(_person),
):
    """Return this person's view: agents, groups and labels.

    No rows mean defaults. Agents keep their own name, handle, grants and
    status; only this person's display fields are added.
    """
    user_id = await _owner(request, user)
    store = _get_store(request)
    by_id, visible = await _directory(request, user)
    rows = await store.all_rows(user_id)
    groups = await store.list_groups(user_id)
    labels = await store.list_labels(user_id)

    labels_by_agent = await store.agent_labels(user_id, sorted(visible))

    agents = []
    for cid in sorted(visible):
        base = by_id.get(cid)
        if base is None:
            continue
        row = next((r for r in rows if r["agent_id"] == cid), None)
        name = base.get("display_name") or base.get("handle") or cid
        if row and row["shown_name"]:
            name = row["shown_name"]
        agents.append(
            {
                "agent_id": cid,
                "shown_name": name,
                "colour": (row or {}).get("colour", ""),
                "labels": labels_by_agent.get(cid, []),
                "group_id": (row or {}).get("group_id"),
                "position": (row or {}).get("position", 0),
                "hidden": (row or {}).get("hidden", False),
            }
        )

    # Sort agents by group position then position within group,
    # with ungrouped agents ("Not grouped") at the end.
    grouped: dict[int, list[dict]] = {}
    ungrouped: list[dict] = []
    for a in agents:
        gid = a["group_id"]
        if gid is not None:
            grouped.setdefault(gid, []).append(a)
        else:
            ungrouped.append(a)
    sorted_agents: list[dict] = []
    for gid in sorted(grouped.keys()):
        # Sort within group by position
        grouped[gid].sort(key=lambda a: a["position"])
        sorted_agents.extend(grouped[gid])
    sorted_agents.extend(ungrouped)

    return {
        "revision": await store.revision(user_id),
        "agents": sorted_agents,
        "groups": groups,
        "labels": labels,
    }


# ---------------------------------------------------------------------------
# One agent
# ---------------------------------------------------------------------------


@router.patch("/api/agents/view/agents/{agent_id}")
async def patch_agent(
    request: Request,
    agent_id: str,
    body: AgentPatch,
    user: CurrentUser = Depends(_person),
):
    """Rename (shown_name), colour, hide/show, or set one agent's labels."""
    user_id = await _owner(request, user)
    await _require_visible(request, user, agent_id)
    store = _get_store(request)
    # _directory already fetched the visibility info; reuse it rather than
    # looking up the directory a second time.
    by_id, visible = await _directory(request, user)
    fields: dict = {}
    try:
        if body.shown_name is not None:
            if body.shown_name == "":
                fields["shown_name"] = None
            else:
                fields["shown_name"] = clean_text(body.shown_name, 40, "shown_name")
        if body.colour is not None:
            fields["colour"] = _clean_colour_or_400(body.colour)
        if body.hidden is not None:
            fields["hidden"] = 1 if body.hidden else 0
    except AgentViewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # If nothing changed, return the current view without bumping revision
    # or publishing an event (the NIT: "Return the view without bumping when
    # nothing changes").
    if not fields and body.labels is None:
        return await get_agent_view(request, user)

    revision = await _write(store.patch_agent(user_id, agent_id, fields, body.labels))
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


# ---------------------------------------------------------------------------
# Layout (one drag = one transaction)
# ---------------------------------------------------------------------------


@router.put("/api/agents/view/layout")
async def put_layout(
    request: Request,
    body: LayoutIn,
    user: CurrentUser = Depends(_person),
):
    """Place every agent in one transaction.

    An agent id named here gets its new group; ids named only by being absent
    keep their current group. The layout must name every agent once: the
    duplicates and stale-revision cases are rejected, and a group that belongs
    to another person is a 404.
    """
    user_id = await _owner(request, user)
    store = _get_store(request)

    # Check revision FIRST - if stale, return 409 regardless of layout validity
    if body.revision != await store.revision(user_id):
        current = await get_agent_view(request, user)
        return JSONResponse(
            {"error": "stale revision", "current": current},
            status_code=409,
        )

    # --- Validate layout body using the typed LayoutGroup model ---
    # store.list_groups() returns dicts; extract the id for comparison
    existing_group_ids = {g["id"] for g in await store.list_groups(user_id)}
    group_ids_in_body = set()
    for g in body.groups:
        if g.id in group_ids_in_body:
            raise HTTPException(status_code=400, detail="duplicate group id in layout")
        group_ids_in_body.add(g.id)
        if g.id not in existing_group_ids:
            raise HTTPException(status_code=404, detail="group not found")

    # --- Build the ordered list from the layout ---
    group_agents: dict[int, list[str]] = {}
    # Preserve the order of groups as given in the body
    group_order: list[int] = []
    for g in body.groups:
        group_agents[g.id] = g.agents
        group_order.append(g.id)
        # Validate no duplicate agent in a single group
        if len(set(g.agents)) != len(g.agents):
            raise HTTPException(status_code=400, detail="duplicate agent in a group")

    ordered: list[str] = []
    for gid in group_order:
        ordered.extend(group_agents[gid])
    for agent_id in body.ungrouped:
        ordered.append(agent_id)

    # --- Validate no agent named more than once across all groups/ungrouped ---
    if len(set(ordered)) != len(ordered):
        raise HTTPException(status_code=400, detail="agent named more than once")

    visible = await _visible_agent_ids(request, user)
    for agent_id in ordered:
        if agent_id not in visible:
            raise HTTPException(status_code=400, detail="unknown agent")

    # --- Apply the layout in one transaction (revision already checked) ---
    revision = await store.apply_layout(user_id, ordered, group_agents, visible)
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------


@router.post("/api/agents/view/groups")
async def create_group(
    request: Request,
    body: GroupIn,
    user: CurrentUser = Depends(_person),
):
    """Create a group and put the named agents in it, one transaction."""
    user_id = await _owner(request, user)
    await _require_visible_agents(request, user, body.agents)
    name = _clean_or_400(body.name, 24, "group name")
    if name == "":
        raise HTTPException(status_code=400, detail="group name is required")
    colour = _clean_colour_or_400(body.colour)
    store = _get_store(request)
    revision = await _write(store.create_group_with_members(user_id, name, colour, body.agents))
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


@router.patch("/api/agents/view/groups/{group_id}")
async def patch_group(
    request: Request,
    group_id: int,
    body: GroupPatch,
    user: CurrentUser = Depends(_person),
):
    """Rename, recolour or collapse a group. A group of another person is 404."""
    user_id = await _owner(request, user)
    store = _get_store(request)
    fields: dict = {}
    if body.name is not None:
        name = _clean_or_400(body.name, 24, "group name")
        if name == "":
            raise HTTPException(status_code=400, detail="group name is required")
        fields["name"] = name
    if body.colour is not None:
        fields["colour"] = _clean_colour_or_400(body.colour)
    if body.collapsed is not None:
        fields["collapsed"] = 1 if body.collapsed else 0
    if not fields:
        raise HTTPException(status_code=400, detail="no fields to update")
    revision = await store.patch_group(user_id, group_id, **fields)
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


@router.delete("/api/agents/view/groups/{group_id}")
async def delete_group(
    request: Request,
    group_id: int,
    user: CurrentUser = Depends(_person),
):
    """Delete a group; its agents keep their order and lose the group."""
    user_id = await _owner(request, user)
    store = _get_store(request)
    revision = await store.delete_group(user_id, group_id)
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------


@router.post("/api/agents/view/labels")
async def create_label(
    request: Request,
    body: LabelIn,
    user: CurrentUser = Depends(_person),
):
    """Create a label (small coloured tag) for this person."""
    user_id = await _owner(request, user)
    text = _clean_or_400(body.text, 16, "label text")
    if text == "":
        raise HTTPException(status_code=400, detail="label text is required")
    colour = _clean_colour_or_400(body.colour)
    store = _get_store(request)
    label_id, revision = await _write(store.create_label_and_bump(user_id, text, colour))
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


@router.patch("/api/agents/view/labels/{label_id}")
async def patch_label(
    request: Request,
    label_id: int,
    body: LabelPatch,
    user: CurrentUser = Depends(_person),
):
    """Rename or recolour a label. A label of another person is 404."""
    user_id = await _owner(request, user)
    store = _get_store(request)
    fields: dict = {}
    if body.text is not None:
        text = _clean_or_400(body.text, 16, "label text")
        if text == "":
            raise HTTPException(status_code=400, detail="label text is required")
        fields["text"] = text
    if body.colour is not None:
        fields["colour"] = _clean_colour_or_400(body.colour)
    if not fields:
        raise HTTPException(status_code=400, detail="no fields to update")
    revision = await store.patch_label(user_id, label_id, **fields)
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


@router.delete("/api/agents/view/labels/{label_id}")
async def delete_label(
    request: Request,
    label_id: int,
    user: CurrentUser = Depends(_person),
):
    """Delete a label and remove it from every agent of this person, in one
    transaction."""
    user_id = await _owner(request, user)
    store = _get_store(request)
    revision = await store.delete_label(user_id, label_id)
    await _publish_changed(request, user_id, revision)
    return await get_agent_view(request, user)


async def _require_visible_agents(request: Request, user: CurrentUser, agent_ids: list[str]) -> None:
    if not agent_ids:
        return
    visible = await _visible_agent_ids(request, user)
    unknown = [a for a in agent_ids if a not in visible]
    if unknown:
        raise HTTPException(status_code=404, detail="not found")
