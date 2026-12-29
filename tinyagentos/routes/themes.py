from __future__ import annotations
from pathlib import Path

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from tinyagentos.auth_context import require_admin
from tinyagentos.keyed_lock import KeyedLock, finish_first
from tinyagentos.middleware.upload_body_limit import register_upload_cap
from tinyagentos.safe_archive import remove_folder
from tinyagentos.themes.package import (
    THEME_ASSET_TYPES,
    ThemePackageError,
    is_theme_asset,
    is_theme_folder,
    open_theme_package,
    theme_in_place,
)

router = APIRouter()

# Installing and removing one theme take turns.
_theme_lock = KeyedLock().hold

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

async def _put_theme(request: Request, package_zip, manifest: dict) -> None:
    """Files and registration together: if one fails, the old theme stays."""
    async with _theme_lock(manifest["id"].casefold()):
        with theme_in_place(package_zip, manifest, _themes_root(request)):
            await request.app.state.themes.install(
                theme_id=manifest["id"], name=manifest["name"],
                version=manifest["version"], config={
                    "tokens": manifest.get("tokens", {}), "structure": manifest.get("structure", {}),
                    "effects": manifest.get("effects", []), "requires": manifest.get("requires", []),
                    "wallpaper": manifest.get("wallpaper"),
                })


async def _drop_theme(request: Request, theme_id: str) -> bool:
    async with _theme_lock(theme_id.casefold()):
        removed = await request.app.state.themes.remove(theme_id)
        remove_folder(_themes_root(request).resolve() / theme_id)
        return removed

@router.post("/api/themes/install", dependencies=[Depends(require_admin)])
async def install_theme(request: Request, package: UploadFile = File(...)):
    # Read one byte past the cap so an oversized upload is detected without
    # buffering the rest of it (same pattern as the userspace app installer).
    data = await package.read(_MAX_THEME_PACKAGE_BYTES + 1)
    if len(data) > _MAX_THEME_PACKAGE_BYTES:
        return JSONResponse({"error": "theme package too large (32 MB max)"}, status_code=413)
    try:
        package_zip, manifest = open_theme_package(data)
        await finish_first(_put_theme(request, package_zip, manifest))
    except ThemePackageError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return {"theme_id": manifest["id"]}

@router.delete("/api/themes/{theme_id}", dependencies=[Depends(require_admin)])
async def remove_theme(request: Request, theme_id: str):
    if not is_theme_folder(theme_id):
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"status": "ok", "removed": await finish_first(_drop_theme(request, theme_id))}

@router.get("/api/themes/{theme_id}/assets/{path:path}")
async def theme_asset(request: Request, theme_id: str, path: str):
    if not is_theme_folder(theme_id):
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
