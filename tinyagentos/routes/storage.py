"""Storage areas API (admin only): see drives, adopt one, choose content homes."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import require_admin
from tinyagentos.storage import homes, service
from tinyagentos.storage.service import StorageError
from tinyagentos.storage.store import StorageAreaStore

router = APIRouter(dependencies=[Depends(require_admin)])


class AdoptBody(BaseModel):
    name: str
    content: list[str]


class HomeBody(BaseModel):
    area_id: str


def _store(request: Request) -> StorageAreaStore:
    return request.app.state.storage_areas


def _fail(exc: StorageError) -> JSONResponse:
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


@router.get("/api/storage/areas")
async def list_areas(request: Request):
    try:
        return {"areas": await service.list_areas(_store(request))}
    except StorageError as exc:
        return _fail(exc)


@router.post("/api/storage/areas/{area_id}/adopt", status_code=201)
async def adopt_area(request: Request, area_id: str, body: AdoptBody):
    try:
        return await service.adopt(_store(request), area_id, body.name, body.content)
    except StorageError as exc:
        return _fail(exc)


@router.put("/api/storage/content/{kind}")
async def set_content_home(request: Request, kind: str, body: HomeBody):
    try:
        return await service.set_home(_store(request), kind, body.area_id)
    except StorageError as exc:
        return _fail(exc)
    except homes.HomesFileError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=500)


@router.get("/api/storage/content")
async def get_content(request: Request):
    # A damaged homes file is reported, not a bare 500: the controller still
    # runs (it started anyway), and the person needs to know what is wrong.
    broken = homes.fault()
    if broken is not None:
        return JSONResponse({"detail": broken}, status_code=503)
    return await asyncio.to_thread(service.describe_content)
