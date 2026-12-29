"""Owner choice: open one Store service app's port to the network.

Store service apps listen on 127.0.0.1 and are opened through the signed-in
``/apps/{id}/`` proxy. Some apps are meant to be reached directly by other
devices (a media server for TVs, for example). Opening one is an explicit
per-app owner choice made here, never a manifest or install-request field.

    GET /api/apps/{app_id}/network   -> {"app_id", "lan", "bind"}
    PUT /api/apps/{app_id}/network   {"lan": true|false}

While an app is open, its raw port is reachable by anyone who can reach
the controller, WITHOUT the taOS sign-in; the app's own sign-in (if it has
one) is all that protects it. Docker-backed apps only for now.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from tinyagentos.installers.exposure_migration import resolve_apps_dir
from tinyagentos.installers.port_exposure import (
    apply_network_exposure,
    bind_address,
    lan_exposed,
    set_lan_exposed,
    valid_app_id,
)


async def _require_admin_or_local_token(request: Request) -> None:
    if getattr(request.state, "is_admin", False):
        return
    if getattr(request.state, "via", None) == "local_token":
        return
    raise HTTPException(status_code=403, detail="forbidden")


# Mounted through tinyagentos.routes.apps (which includes this router).
router = APIRouter(dependencies=[Depends(_require_admin_or_local_token)])


def _docker_app_dir(request: Request, app_id: str):
    if not valid_app_id(app_id):
        return None
    apps_dir = resolve_apps_dir(request.app.state)
    if apps_dir is None:
        return None
    app_dir = apps_dir / app_id
    if not (app_dir / "docker-compose.yaml").is_file():
        return None
    return app_dir


@router.get("/api/apps/{app_id}/network")
async def get_app_network(app_id: str, request: Request):
    app_dir = _docker_app_dir(request, app_id)
    if app_dir is None:
        return JSONResponse({"error": "not an installed Docker service app"}, status_code=404)
    return {"app_id": app_id, "lan": lan_exposed(app_dir), "bind": bind_address(app_dir)}


@router.put("/api/apps/{app_id}/network")
async def put_app_network(app_id: str, request: Request):
    app_dir = _docker_app_dir(request, app_id)
    if app_dir is None:
        return JSONResponse({"error": "not an installed Docker service app"}, status_code=404)
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("lan"), bool):
        return JSONResponse({"error": "body must be {\"lan\": true|false}"}, status_code=400)

    previous = lan_exposed(app_dir)
    set_lan_exposed(app_dir, body["lan"])
    result = await apply_network_exposure(app_dir.parent, app_id)
    if not result.get("success"):
        if not result.get("changed"):
            # Nothing on disk moved: put the stored choice back.
            set_lan_exposed(app_dir, previous)
        return JSONResponse({"app_id": app_id, "lan": lan_exposed(app_dir), **result}, status_code=502)
    return {"app_id": app_id, "lan": body["lan"], **result}
