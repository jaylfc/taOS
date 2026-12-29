"""Cluster worker-hosted services (read/list/rename)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import require_admin

router = APIRouter()
_ADMIN = [Depends(require_admin)]


class RenameBody(BaseModel):
    label: str


@router.get("/api/cluster/services", dependencies=_ADMIN)
async def list_cluster_services(request: Request):
    store = getattr(request.app.state, "cluster_service_store", None)
    if store is None:
        return []
    return await store.list()


@router.patch("/api/cluster/services/{service_id}", dependencies=_ADMIN)
async def rename_cluster_service(service_id: str, body: RenameBody, request: Request):
    store = getattr(request.app.state, "cluster_service_store", None)
    if store is None:
        return JSONResponse({"detail": "not found"}, status_code=404)
    try:
        rec = await store.rename(service_id, body.label)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    if rec is None:
        return JSONResponse({"detail": "not found"}, status_code=404)
    from tinyagentos.cluster.service_registry import reconcile_services_for_app
    await reconcile_services_for_app(request.app)
    return rec
