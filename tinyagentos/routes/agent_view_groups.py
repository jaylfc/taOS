"""Group and label routes for the per-person agent view.

A missing or foreign group or label is 404. The store raises inside the
write, so the revision does not change and this module does not publish.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from tinyagentos.agent_view_schema import MAX_GROUP_NAME, MAX_LABEL_TEXT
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

router = APIRouter()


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


async def _answered(request: Request, user: CurrentUser):
    # Imported here so this module can be included by agent_view without a cycle.
    from tinyagentos.routes.agent_view import get_agent_view

    return await get_agent_view(request, user)


async def _require_visible_agents(request: Request, user: CurrentUser, agent_ids: list[str]) -> None:
    if not agent_ids:
        return
    _by_id, visible, incomplete = await _directory_with_status(request, user)
    if any(agent_id not in visible for agent_id in agent_ids):
        if incomplete:
            raise HTTPException(
                status_code=503,
                detail="agent list is incomplete; try again",
            )
        raise HTTPException(status_code=404, detail="not found")


@router.post("/api/agents/view/groups")
async def create_group(request: Request, body: GroupIn, user: CurrentUser = Depends(_person)):
    """Create a group and put the named agents in it, one transaction."""
    user_id = await _owner(request, user)
    await _require_visible_agents(request, user, body.agents)
    name = _clean_or_400(body.name, MAX_GROUP_NAME, "group name")
    if name == "":
        raise HTTPException(status_code=400, detail="group name is required")
    colour = _clean_colour_or_400(body.colour)
    revision = await _write(
        _get_store(request).create_group_with_members(user_id, name, colour, body.agents)
    )
    await _publish_changed(request, user_id, revision)
    return await _answered(request, user)


@router.patch("/api/agents/view/groups/{group_id}")
async def patch_group(
    request: Request, group_id: int, body: GroupPatch, user: CurrentUser = Depends(_person),
):
    """Rename, recolour or collapse a group. A missing or foreign group is 404."""
    user_id = await _owner(request, user)
    fields: dict = {}
    if body.name is not None:
        name = _clean_or_400(body.name, MAX_GROUP_NAME, "group name")
        if name == "":
            raise HTTPException(status_code=400, detail="group name is required")
        fields["name"] = name
    if body.colour is not None:
        fields["colour"] = _clean_colour_or_400(body.colour)
    if body.collapsed is not None:
        fields["collapsed"] = 1 if body.collapsed else 0
    if not fields:
        raise HTTPException(status_code=400, detail="no fields to update")
    revision = await _write(_get_store(request).patch_group(user_id, group_id, **fields))
    await _publish_changed(request, user_id, revision)
    return await _answered(request, user)


@router.delete("/api/agents/view/groups/{group_id}")
async def delete_group(request: Request, group_id: int, user: CurrentUser = Depends(_person)):
    """Delete a group; its agents keep their order and lose the group."""
    user_id = await _owner(request, user)
    revision = await _write(_get_store(request).delete_group(user_id, group_id))
    await _publish_changed(request, user_id, revision)
    return await _answered(request, user)


@router.post("/api/agents/view/labels")
async def create_label(request: Request, body: LabelIn, user: CurrentUser = Depends(_person)):
    """Create a label (small coloured tag) for this person."""
    user_id = await _owner(request, user)
    text = _clean_or_400(body.text, MAX_LABEL_TEXT, "label text")
    if text == "":
        raise HTTPException(status_code=400, detail="label text is required")
    colour = _clean_colour_or_400(body.colour)
    _label_id, revision = await _write(
        _get_store(request).create_label_and_bump(user_id, text, colour)
    )
    await _publish_changed(request, user_id, revision)
    return await _answered(request, user)


@router.patch("/api/agents/view/labels/{label_id}")
async def patch_label(
    request: Request, label_id: int, body: LabelPatch, user: CurrentUser = Depends(_person),
):
    """Rename or recolour a label. A missing or foreign label is 404."""
    user_id = await _owner(request, user)
    fields: dict = {}
    if body.text is not None:
        text = _clean_or_400(body.text, MAX_LABEL_TEXT, "label text")
        if text == "":
            raise HTTPException(status_code=400, detail="label text is required")
        fields["text"] = text
    if body.colour is not None:
        fields["colour"] = _clean_colour_or_400(body.colour)
    if not fields:
        raise HTTPException(status_code=400, detail="no fields to update")
    revision = await _write(_get_store(request).patch_label(user_id, label_id, **fields))
    await _publish_changed(request, user_id, revision)
    return await _answered(request, user)


@router.delete("/api/agents/view/labels/{label_id}")
async def delete_label(request: Request, label_id: int, user: CurrentUser = Depends(_person)):
    """Delete a label and remove it from every agent of this person."""
    user_id = await _owner(request, user)
    revision = await _write(_get_store(request).delete_label(user_id, label_id))
    await _publish_changed(request, user_id, revision)
    return await _answered(request, user)
