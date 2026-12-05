"""Settings and control endpoints for the taOS idle / screensaver engine."""

from __future__ import annotations

import json
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.idle import IdleEngine

router = APIRouter()


def _engine(request: Request) -> IdleEngine:
    eng = getattr(request.app.state, "idle_engine", None)
    if eng is None:
        data_dir = getattr(request.app.state, "data_dir", None)
        try:
            data_dir = data_dir or (request.app.state.config_path.parent)
        except Exception:
            data_dir = None
        eng = IdleEngine(data_dir=data_dir)
        request.app.state.idle_engine = eng
    return eng


def _settings_payload(eng: IdleEngine) -> dict:
    st = eng.status()
    return {
        "enabled": st["enabled"],
        "saver": st["saver"],
        "saver_name": st["saver_name"],
        "screensaver": st["screensaver"],
        "screensaver_after": st["screensaver_after"],
        "screensaver_after_minutes": st["screensaver_after_minutes"],
        "screensaver_after_seconds": st["screensaver_after_seconds"],
        "start_after": st["start_after"],
        "display_off_after": st["display_off_after"],
        "display_off_after_minutes": st["display_off_after_minutes"],
        "display_off_after_seconds": st["display_off_after_seconds"],
        "displays_off_after": st["displays_off_after"],
        "not_while_playing_media": st["not_while_playing_media"],
        "frame_rate_cap": st["frame_rate_cap"],
        "available_savers": st["available_savers"],
        "status": st,
    }


@router.get("/api/settings/screensaver")
@router.get("/api/settings/screen-saver")
@router.get("/api/settings/screen_saver")
@router.get("/api/settings/screensaver-display")
@router.get("/api/settings/screen-saver-and-display")
@router.get("/api/settings/screen-saver-display")
@router.get("/api/settings/display")
@router.get("/api/settings/display-sleep")
@router.get("/api/settings/screen_saver")
@router.get("/api/settings/display-sleep")
@router.get("/api/settings/display_sleep")
@router.get("/api/settings/idle")
async def get_screensaver_settings(request: Request):
    eng = _engine(request)
    return JSONResponse(_settings_payload(eng))


@router.put("/api/settings/screensaver")
@router.put("/api/settings/screen-saver")
@router.put("/api/settings/screen_saver")
@router.put("/api/settings/screensaver-display")
@router.put("/api/settings/screen-saver-and-display")
@router.put("/api/settings/screen-saver-display")
@router.put("/api/settings/display")
@router.put("/api/settings/display-sleep")
@router.put("/api/settings/screen_saver")
@router.put("/api/settings/display-sleep")
@router.put("/api/settings/display_sleep")
@router.put("/api/settings/idle")
async def put_screensaver_settings(request: Request):
    eng = _engine(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    for k, v in body.items():
        eng.set(k, v)
    return JSONResponse(_settings_payload(eng))


@router.get("/api/screensaver")
@router.get("/api/screensaver/status")
@router.get("/api/idle")
@router.get("/api/idle/status")
async def idle_status(request: Request):
    eng = _engine(request)
    return JSONResponse(eng.status())


@router.post("/api/idle/inhibit")
async def idle_inhibit(request: Request):
    eng = _engine(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    reason = body.get("reason", body.get("r", ""))
    minutes = body.get("minutes", body.get("m", 0))
    # support path-style via query
    if "reason" in request.query_params:
        reason = request.query_params.get("reason")
    if "minutes" in request.query_params:
        minutes = request.query_params.get("minutes")
    eng.inhibit(reason, minutes)
    return JSONResponse({"ok": True, "status": eng.status()})


@router.post("/api/idle/preview")
async def idle_preview(request: Request):
    eng = _engine(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    saver = body.get("saver", body.get("name"))
    if saver is None and "saver" in request.query_params:
        saver = request.query_params.get("saver")
    result = eng.preview(saver)
    return JSONResponse({"ok": True, "saver": result, "status": eng.status()})


@router.post("/api/idle/set")
@router.put("/api/idle/set")
async def idle_set(request: Request):
    eng = _engine(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    # support {key, value} or {key: value}
    if "key" in body:
        eng.set(body.get("key"), body.get("value"))
    else:
        for k, v in body.items():
            eng.set(k, v)
    # query params
    if "key" in request.query_params:
        eng.set(request.query_params.get("key"), request.query_params.get("value"))
    return JSONResponse({"ok": True, "status": eng.status()})
