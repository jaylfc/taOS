"""Cluster worker-hosted services (read/list/rename)."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.routes.auth import _require_admin

router = APIRouter()


class RenameBody(BaseModel):
    label: str


@router.get("/api/cluster/services")
async def list_cluster_services(request: Request):
    ok, err = _require_admin(request)
    if not ok:
        return err
    store = getattr(request.app.state, "cluster_service_store", None)
    if store is None:
        return []
    return await store.list()


@router.patch("/api/cluster/services/{service_id}")
async def rename_cluster_service(service_id: str, body: RenameBody, request: Request):
    ok, err = _require_admin(request)
    if not ok:
        return err
    store = getattr(request.app.state, "cluster_service_store", None)
    if store is None:
        return JSONResponse({"detail": "not found"}, status_code=404)
    try:
        rec = await store.rename(service_id, body.label)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    if rec is None:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return rec
