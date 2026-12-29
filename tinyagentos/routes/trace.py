"""Trace write / read HTTP surface.

POST /api/trace — any taOS-owned caller records an event. agent_name
picks the per-agent, per-hour bucket in the home-folder mount.

GET /api/agents/{name}/trace: librarian reads structured history. Audit
rows (SERVER_ONLY_KINDS) are returned only to the user whose ``user_id``
they carry.

GET /api/trace/search: text search over every agent the caller may read.

GET /api/trace/failures: the failures over every agent the caller may read,
grouped so the same failure is one line with a count.

GET /api/agents/{name}/otel-spans — OTel span store (Phase 1 foundation).

POST /api/lifecycle/notify — LiteLLM callback resets keep-alive timer.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.otel.span_store import _safe_slug
from tinyagentos.trace_failures import failures
from tinyagentos.trace_rules import visible_to
from tinyagentos.trace_search import BadSearch, Filters, search, trace_agents
from tinyagentos.trace_store import SCHEMA_VERSION, SERVER_ONLY_KINDS, VALID_KINDS

logger = logging.getLogger(__name__)

from tinyagentos.auth_context import can_access_agent, require_agent_access

router = APIRouter()


class TraceIn(BaseModel):
    agent_name: str
    kind: str
    id: str | None = None
    trace_id: str | None = None
    parent_id: str | None = None
    created_at: float | None = None
    channel_id: str | None = None
    thread_id: str | None = None
    backend_name: str | None = None
    model: str | None = None
    duration_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    error: str | None = None
    payload: dict = Field(default_factory=dict)


@router.post("/api/trace")
async def post_trace(request: Request, body: TraceIn):
    registry = getattr(request.app.state, "trace_registry", None)
    if registry is None:
        return JSONResponse({"error": "trace registry not configured"}, status_code=503)
    if body.kind not in VALID_KINDS:
        return JSONResponse({"error": f"unknown kind {body.kind!r}"}, status_code=400)
    if body.kind in SERVER_ONLY_KINDS:
        return JSONResponse({"error": f"kind {body.kind!r} is written by taOS only"}, status_code=400)
    if body.kind == "task_report":
        return JSONResponse({"error": "kind 'task_report' is written by taOS only"}, status_code=400)
    agent_name = getattr(request.state, "agent_name", None) or body.agent_name
    safe_slug = _safe_slug(agent_name)
    # A bound token is already pinned to its own agent above; a person (or the
    # host token) may record only for an agent they may act on.
    await require_agent_access(request, safe_slug)
    if not agent_name or safe_slug == "_system":
        return JSONResponse({"error": f"invalid agent_name {agent_name!r}"}, status_code=400)
    store = await registry.get(safe_slug)
    env = await store.record(body.kind, **body.model_dump(exclude={"agent_name", "kind"}))
    return {"id": env["id"], "agent_name": safe_slug, "schema_version": SCHEMA_VERSION}


@router.get("/api/agents/{name}/trace")
async def list_agent_trace(
    request: Request,
    name: str,
    kind: str | None = None,
    channel_id: str | None = None,
    trace_id: str | None = None,
    since: float | None = None,
    until: float | None = None,
    limit: int = 100,
):
    await require_agent_access(request, _safe_slug(name))
    registry = getattr(request.app.state, "trace_registry", None)
    if registry is None:
        return JSONResponse({"error": "trace registry not configured"}, status_code=503)
    safe_slug = _safe_slug(name)
    if not name or safe_slug == "_system":
        return JSONResponse({"error": f"invalid agent_name {name!r}"}, status_code=400)
    store = await registry.get(safe_slug)
    audit_only = kind in SERVER_ONLY_KINDS
    events = await store.list(
        kind=kind, channel_id=channel_id, trace_id=trace_id,
        since=since, until=until,
        # Audit rows are filtered per user below; read the widest window so
        # other accounts' rows do not crowd the caller's own out of the slice.
        limit=1000 if audit_only else limit,
    )
    uid = getattr(request.state, "user_id", None)
    events = [e for e in events if visible_to(e, uid)][: max(1, min(limit, 1000))]
    return {"agent_name": safe_slug, "schema_version": SCHEMA_VERSION, "events": events}


@router.get("/api/trace/search")
async def search_trace(
    request: Request,
    q: str = Query(max_length=500),
    agent: str | None = None,
    kind: str | None = None,
    errors_only: bool = False,
    since: float | None = Query(None, allow_inf_nan=False),
    until: float | None = Query(None, allow_inf_nan=False),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, max_length=1000),
):
    """Search the traces of every agent the caller may read, newest first.

    Same access as ``GET /api/agents/{name}/trace``, asked per agent before any
    of its files is opened. An agent left out is not mentioned in the answer.
    """
    data_dir = Path(request.app.state.data_dir)
    if agent is not None:
        slug = _safe_slug(agent)
        await require_agent_access(request, slug)
        if slug == "_system":
            return JSONResponse({"error": f"invalid agent {agent!r}"}, status_code=400)
        agents = [slug]
    else:
        folders = await asyncio.to_thread(trace_agents, data_dir)
        agents = [slug for slug in folders if await can_access_agent(request, slug)]
    if kind is not None and kind not in VALID_KINDS:
        return JSONResponse({"error": f"unknown kind {kind!r}"}, status_code=400)
    filters = Filters(q=q, user_id=getattr(request.state, "user_id", None), kind=kind,
                      errors_only=errors_only, since=since, until=until)
    try:
        return await asyncio.to_thread(search, data_dir, agents, filters, limit=limit, cursor=cursor)
    except BadSearch as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

@router.get("/api/trace/failures")
async def trace_failures(
    request: Request,
    agent: str | None = None,
    kind: str | None = None,
    since: float | None = Query(None, allow_inf_nan=False),
    until: float | None = Query(None, allow_inf_nan=False),
    cursor: str | None = Query(None, max_length=1000),
):
    """The failures of every agent the caller may read, grouped: the same failure, once.

    Same access as ``GET /api/agents/{name}/trace``, asked per agent before any
    of its files is opened. An agent left out is not mentioned in the answer.
    A group counts only the stretch this answer read; when ``complete`` is
    false, go on with ``next_cursor`` and add the counts up.
    """
    data_dir = Path(request.app.state.data_dir)
    if agent is not None:
        slug = _safe_slug(agent)
        await require_agent_access(request, slug)
        if slug == "_system":
            return JSONResponse({"error": f"invalid agent {agent!r}"}, status_code=400)
        agents = [slug]
    else:
        folders = await asyncio.to_thread(trace_agents, data_dir)
        agents = [slug for slug in folders if await can_access_agent(request, slug)]
    if kind is not None and kind not in VALID_KINDS:
        return JSONResponse({"error": f"unknown kind {kind!r}"}, status_code=400)
    filters = Filters(q="", user_id=getattr(request.state, "user_id", None), kind=kind,
                      errors_only=True, since=since, until=until)
    try:
        return await asyncio.to_thread(failures, data_dir, agents, filters, cursor=cursor)
    except BadSearch as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.get("/api/agents/{name}/otel-spans")
async def list_agent_otel_spans(
    request: Request,
    name: str,
    trace_id: str | None = None,
    since: float | None = None,
    until: float | None = None,
    limit: int = 100,
):
    """Return OTel spans for an agent from its per-agent otel-spans.db.

    Mirrors the shape of GET /api/agents/{name}/trace. The span_store
    registry is mounted on app.state.span_store_registry (set by the Phase 2
    receiver; falls back gracefully when absent). Returns an empty list when
    no spans exist yet — never 503 on a missing registry (the store is
    lazily created on first write).
    """
    await require_agent_access(request, name)
    registry = getattr(request.app.state, "span_store_registry", None)
    if registry is None:
        return {"agent_name": name, "spans": []}
    store = await registry.get(name)
    spans = await store.query_spans(
        agent_name=name,
        trace_id=trace_id,
        since=since,
        until=until,
        limit=limit,
    )
    return {"agent_name": name, "spans": spans}


class LifecycleNotifyIn(BaseModel):
    backend_name: str


@router.post("/api/lifecycle/notify")
async def notify_lifecycle(request: Request, body: LifecycleNotifyIn):
    mgr = getattr(request.app.state, "lifecycle_manager", None)
    if mgr is None:
        return JSONResponse({"error": "lifecycle manager not configured"}, status_code=503)
    try:
        mgr.notify_task_complete(body.backend_name)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return {"status": "noted", "backend_name": body.backend_name}
