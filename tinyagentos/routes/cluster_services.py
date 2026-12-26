"""Cluster worker-hosted services (read/list/rename)."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

router = APIRouter()


def _require_admin(request: Request):
    # local admin session guard (same shape as cluster routes)
    from tinyagentos.routes.cluster import _require_admin as _ra
    return _ra(request)


class RenameBody(BaseModel):
    label: str


@router.get("/api/cluster/services")
async def list_cluster_services(request: Request):
    ok, _ = _require_admin(request)
    if not ok:
        return JSONResponse({"detail": "forbidden"}, status_code=403)
    store = getattr(request.app.state, "cluster_service_store", None)
    if store is None:
        return []
    return await store.list()


@router.patch("/api/cluster/services/{service_id}")
async def rename_cluster_service(service_id: str, body: RenameBody, request: Request):
    ok, _ = _require_admin(request)
    if not ok:
        return JSONResponse({"detail": "forbidden"}, status_code=403)
    store = getattr(request.app.state, "cluster_service_store", None)
    if store is None:
        return JSONResponse({"detail": "not found"}, status_code=404)
    rec = await store.rename(service_id, body.label)
    if rec is None:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return rec
