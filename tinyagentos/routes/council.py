from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/council/roles")
async def api_list_roles(request: Request):
    registry = request.app.state.council_roles
    roles = await registry.list_roles()
    return roles


@router.get("/api/council/members")
async def api_list_members(request: Request):
    store = request.app.state.council_members
    members = await store.list_members()
    return members


class GaugeIn(BaseModel):
    """One role-benchmark record (jaylfc/taOS#2142 S3)."""

    role_slug: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    score: float = Field(ge=0.0, le=100.0)
    suite_version: str = Field(min_length=1)
    submitter: str = Field(min_length=1)
    trusted: bool = False


@router.get("/api/council/gauges")
async def api_list_gauges(request: Request, role: str | None = None,
                          model: str | None = None, trusted: bool | None = None):
    store = request.app.state.council_gauges
    return await store.list_gauges(role_slug=role, model_id=model, trusted=trusted)


@router.post("/api/council/gauges")
async def api_record_gauge(body: GaugeIn, request: Request):
    registry = request.app.state.council_roles
    role = await registry.get_role(body.role_slug)
    if role is None:
        raise HTTPException(status_code=400, detail=f"unknown role {body.role_slug!r}")
    store = request.app.state.council_gauges
    return await store.record_gauge(
        role_slug=body.role_slug,
        model_id=body.model_id,
        score=body.score,
        suite_version=body.suite_version,
        submitter=body.submitter,
        trusted=body.trusted,
    )