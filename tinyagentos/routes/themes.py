from __future__ import annotations
from pathlib import Path

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from tinyagentos.auth_context import require_admin
from tinyagentos.middleware.upload_body_limit import register_upload_cap
from tinyagentos.themes.package import (
    THEME_ASSET_TYPES,
    ThemePackageError,
    extract_theme_package,
    is_theme_asset,
    is_theme_id,
)

router = APIRouter()

# Cap the .taostheme upload so a hostile body is never fully buffered: tokens,
# a wallpaper and a handful of assets fit comfortably, an exhaustion attempt
# does not. The archive's own bomb limits then apply inside extraction.
_MAX_THEME_PACKAGE_BYTES = 32 * 1024 * 1024

# The read() below runs only after FastAPI has already spooled the multipart
# body, so the cap also has to be enforced on the arriving request.
register_upload_cap("/api/themes/install", lambda: _MAX_THEME_PACKAGE_BYTES)


def _themes_root(request: Request) -> Path:
    return Path(request.app.state.data_dir) / "themes"

@router.get("/api/themes")
async def list_themes(request: Request):
    return await request.app.state.themes.list_installed()

@router.post("/api/themes/install", dependencies=[Depends(require_admin)])
async def install_theme(request: Request, package: UploadFile = File(...)):
    # Read one byte past the cap so an oversized upload is detected without
    # buffering the rest of it (same pattern as the userspace app installer).
    data = await package.read(_MAX_THEME_PACKAGE_BYTES + 1)
    if len(data) > _MAX_THEME_PACKAGE_BYTES:
        return JSONResponse({"error": "theme package too large (32 MB max)"}, status_code=413)
    try:
        manifest = extract_theme_package(data, themes_root=_themes_root(request))
    except ThemePackageError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    await request.app.state.themes.install(
        theme_id=manifest["id"], name=manifest["name"],
        version=manifest["version"], config={
            "tokens": manifest.get("tokens", {}), "structure": manifest.get("structure", {}),
            "effects": manifest.get("effects", []), "requires": manifest.get("requires", []),
            "wallpaper": manifest.get("wallpaper"),
        })
    return {"theme_id": manifest["id"]}

@router.delete("/api/themes/{theme_id}", dependencies=[Depends(require_admin)])
async def remove_theme(request: Request, theme_id: str):
    import shutil
    if not is_theme_id(theme_id):
        return JSONResponse({"error": "not found"}, status_code=404)
    removed = await request.app.state.themes.remove(theme_id)
    root = _themes_root(request).resolve()
    d = (root / theme_id).resolve()
    if d.is_relative_to(root) and d != root and d.exists():
        shutil.rmtree(d, ignore_errors=True)
    return {"status": "ok", "removed": removed}

@router.get("/api/themes/{theme_id}/assets/{path:path}")
async def theme_asset(request: Request, theme_id: str, path: str):
    if not is_theme_id(theme_id):
        return JSONResponse({"error": "not found"}, status_code=404)
    asset_root = (_themes_root(request) / theme_id / "assets").resolve()
    target = (asset_root / path).resolve()
    # asset_root can't escape the themes root (theme_id is a validated slug);
    # is_relative_to then blocks any "../" traversal via the {path:path} segment.
    # The type is checked here too: a theme installed by an older version may
    # hold other files.
    if not is_theme_asset(target.name):
        return JSONResponse({"error": "not found"}, status_code=404)
    if not target.is_relative_to(asset_root) or not target.is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(
        target,
        media_type=THEME_ASSET_TYPES[target.suffix.lower()],
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )
