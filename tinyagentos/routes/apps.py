"""Desktop service icon API.

GET /api/apps/installed -- list installed services that have a recorded
runtime location (host + port). These are the apps that get desktop icons
and can be opened in a taOS web-app window via the service proxy.

Only includes apps with a runtime_host/runtime_port entry, i.e. those
successfully installed via the LXC installer path. Docker-only apps
without proxy routing are excluded until their install path also records
a runtime location.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from packaging.version import InvalidVersion, Version

from tinyagentos.auth_context import require_admin
from tinyagentos.routes.app_network import router as app_network_router

router = APIRouter()
# Owner-only network exposure for Store service apps (admin-gated router).
router.include_router(app_network_router)

_GENERIC_ICON = "/static/app-icons/generic-service.svg"

# Optional, frontend-only desktop apps that ship in the build but are NOT
# installed by default. They live in the Store under "taOS Apps" and the
# desktop launcher hides them until the user installs one. Install state is a
# single row in installed_apps tagged kind="frontend-app" (no runtime/service is
# spawned), so these never appear in /api/apps/installed (which requires a
# runtime location). The frontend owns name/icon/cover; the backend only tracks
# which ids are installed, gated to this allowlist so the endpoint can't be used
# to write arbitrary install rows.
# The platform social apps (reddit, youtube-library, github-browser, x-monitor)
# were DE-SEEDED from the default store: they are unfinished and now live as the
# operator's private App Studio drafts to be finished + published on stream, not
# offered to every user. The Creative Studios remain installable optional apps.
OPTIONAL_FRONTEND_APPS = {
    # Creative Studios: a frontend-only optional app whose install row just
    # flips the launcher visibility, no service spawned.
    "coding-studio", "design-studio", "music-studio", "app-studio", "office-studio",
    "web-studio", "video-studio", "assistant-studio",
}
_FRONTEND_APP_KIND = "frontend-app"

# In-core version for each optional app. When an app becomes a real .taosapp
# package, the package version will win instead of this value.
APP_VERSIONS: dict[str, str] = {
    "coding-studio": "1.0.0",
    "design-studio": "1.0.0",
    "music-studio": "1.0.0",
    "app-studio": "1.0.0",
    "office-studio": "1.0.0",
    "web-studio": "1.0.0",
    "video-studio": "1.0.0",
    "assistant-studio": "1.0.0",
}

# Trust level for each optional app (all current optional apps are first-party).
APP_TRUST: dict[str, str] = {
    "coding-studio": "first-party",
    "design-studio": "first-party",
    "music-studio": "first-party",
    "app-studio": "first-party",
    "office-studio": "first-party",
    "web-studio": "first-party",
    "video-studio": "first-party",
    "assistant-studio": "first-party",
}

# Provenance tier for each optional app (see tinyagentos/userspace/capabilities.py
# for the full tier -> capability model). Every app bundled here ships in the
# core repo and is built by taOS itself, so they are all "first-party" today;
# this is a separate dict from APP_TRUST because provenance is the broader,
# 4-tier classification (first-party/ai-generated/user-uploaded/unknown) while
# trust remains the older first-party/community binary used elsewhere.
APP_PROVENANCE: dict[str, str] = {
    "coding-studio": "first-party",
    "design-studio": "first-party",
    "music-studio": "first-party",
    "app-studio": "first-party",
    "office-studio": "first-party",
    "web-studio": "first-party",
    "assistant-studio": "first-party",
}


def _parse_app_version(version: str) -> Version | None:
    """Parse an app version string into a PEP 440 ``Version``.

    ``packaging`` accepts a leading 'v' and zero-pads short releases, so "1.0"
    and "1.0.0" still compare equal, and it orders pre-releases below the GA of
    the same release instead of discarding them. Returns None when the string
    is not a version at all: an unrecognisable recorded version is unknown, not
    ancient, and the old (0, 0, 0) fallback turned it into a permanent,
    unclearable "update available".
    """
    try:
        return Version(version)
    except (InvalidVersion, TypeError):
        return None


def _resolve_icon(manifest_icon: str, manifest_dir) -> str:
    """Resolve the manifest's icon field to a URL string.

    Accepts:
    - Absolute URL paths like /static/app-icons/gitea.svg  -> returned as-is.
    - http/https URLs                                        -> returned as-is.
    - Relative paths (e.g. icons/gitea.svg) relative to
      the manifest dir -- not currently served, so fall back
      to the generic icon.
    Returns the generic icon if the field is empty.
    """
    if not manifest_icon:
        return _GENERIC_ICON
    if manifest_icon.startswith("/") or manifest_icon.startswith("http"):
        return manifest_icon
    # Relative path -- would need extra static-mount work; use generic for now.
    return _GENERIC_ICON


@router.get("/api/apps/installed")
async def list_installed_apps(request: Request):
    """Return installed services that have a live proxy location.

    Shape per item::

        {
            "app_id": "gitea-lxc",
            "display_name": "Gitea",
            "icon": "/static/app-icons/gitea.svg",
            "url": "/apps/gitea-lxc/",
            "category": "dev-tool",
            "backend": "lxc",
            "status": "running" | "unknown"
        }

    ``status`` is "running" when runtime_host + runtime_port are recorded;
    no live health check is performed here (that would add latency to every
    desktop load).
    """
    installed_apps: object = getattr(request.app.state, "installed_apps", None)
    registry: object = getattr(request.app.state, "registry", None)

    if installed_apps is None:
        return []

    rows = await installed_apps.list_installed()
    result = []

    for row in rows:
        app_id: str = row["app_id"]
        loc = await installed_apps.get_runtime_location(app_id)
        if loc is None:
            # No runtime location -- not accessible via proxy -- skip.
            continue
        if not loc.get("runtime_host") or not loc.get("runtime_port"):
            # Incomplete runtime record -- not proxy-routable yet.
            continue

        # Best-effort manifest lookup for display metadata.
        manifest = registry.get(app_id) if registry is not None else None
        if manifest is not None:
            install_block = getattr(manifest, "install", None) or {}
            if not isinstance(install_block, dict):
                install_block = {}
            display_name: str = (
                install_block.get("display_name")
                or manifest.name
                or app_id
            )
            icon: str = _resolve_icon(
                install_block.get("icon") or manifest.icon or "",
                manifest.manifest_dir,
            )
            category: str = manifest.category or ""
        else:
            display_name = app_id
            icon = _GENERIC_ICON
            category = ""

        backend: str = loc.get("backend") or ""
        ui_path: str = str(loc.get("ui_path") or "/")
        if not ui_path.startswith("/"):
            ui_path = f"/{ui_path}"
        url = f"/apps/{app_id}{ui_path}"

        result.append({
            "app_id": app_id,
            "display_name": display_name,
            "icon": icon,
            "url": url,
            "category": category,
            "backend": backend,
            "status": "running",
        })

    return result


# --------------------------------------------------------------------------- #
# Optional frontend apps -- Store install state and versioned catalog.
# --------------------------------------------------------------------------- #


@router.get("/api/apps/optional/installed")
async def list_installed_optional_apps(request: Request):
    """Return the ids of optional frontend apps the user has installed.

    Shape: {"installed": ["reddit", "x-monitor"]}. The desktop launcher unions
    this with the always-on apps to decide what to show; the Store uses it to
    render Install vs Remove. Unknown/legacy rows are ignored via the allowlist.
    """
    store = getattr(request.app.state, "installed_apps", None)
    if store is None:
        return {"installed": []}
    rows = await store.list_installed()
    installed = [
        r["app_id"]
        for r in rows
        if r["app_id"] in OPTIONAL_FRONTEND_APPS
        and (r.get("metadata") or {}).get("kind") == _FRONTEND_APP_KIND
    ]
    return {"installed": installed}


@router.get("/api/apps/optional/catalog")
async def optional_app_catalog(request: Request):
    """Return version and install state for every allowlisted optional app.

    Shape::

        {
            "apps": [
                {
                    "id": "reddit",
                    "version": "1.0.0",
                    "trust": "first-party",
                    "provenance": "first-party",
                    "source": "core",
                    "installed": true,
                    "update_available": false
                },
                ...
            ]
        }

    ``source`` is always "core" for in-bundle apps. A future .taosapp package
    source would appear here alongside an independent Update button without any
    UI rework.

    ``update_available`` is true only when the app is installed AND the version
    recorded at install time is older than APP_VERSIONS (PEP 440 ordering, so
    a recorded pre-release counts as older than the GA of the same release).
    Freshly installed apps always record the current APP_VERSIONS version, so
    update_available will be false unless an older install row pre-dates a
    version bump. A recorded version that cannot be parsed is reported as no
    update rather than as older than everything.
    """
    store = getattr(request.app.state, "installed_apps", None)

    # Build an index of installed rows keyed by app_id for O(1) lookup.
    installed_index: dict[str, dict] = {}
    if store is not None:
        rows = await store.list_installed()
        for r in rows:
            aid = r["app_id"]
            if aid in OPTIONAL_FRONTEND_APPS and (r.get("metadata") or {}).get("kind") == _FRONTEND_APP_KIND:
                installed_index[aid] = r

    result = []
    for app_id in sorted(OPTIONAL_FRONTEND_APPS):
        current_version = APP_VERSIONS.get(app_id, "1.0.0")
        row = installed_index.get(app_id)
        is_installed = row is not None
        update_available = False
        if is_installed and row is not None:
            recorded_version = _parse_app_version(row.get("version") or "")
            latest_version = _parse_app_version(current_version)
            update_available = (
                recorded_version is not None
                and latest_version is not None
                and recorded_version < latest_version
            )

        # Legacy install rows (from before provenance was recorded) fall back to
        # the APP_PROVENANCE allowlist -- every optional app shipped in-core is
        # first-party, so this is always a safe, non-elevating default.
        provenance = (
            (row.get("metadata") or {}).get("provenance") if row is not None else None
        ) or APP_PROVENANCE.get(app_id, "first-party")

        result.append({
            "id": app_id,
            "version": current_version,
            "trust": APP_TRUST.get(app_id, "first-party"),
            "provenance": provenance,
            "source": "core",
            "installed": is_installed,
            "update_available": update_available,
        })

    return {"apps": result}


@router.post("/api/apps/optional/{app_id}/install", dependencies=[Depends(require_admin)])
async def install_optional_app(app_id: str, request: Request):
    """Mark an optional frontend app installed. Instant -- no service is spawned.

    Rejected unless app_id is in the OPTIONAL_FRONTEND_APPS allowlist so this
    endpoint can't seed arbitrary install rows.
    """
    if app_id not in OPTIONAL_FRONTEND_APPS:
        return JSONResponse({"error": f"not an optional app: {app_id}"}, status_code=404)
    store = getattr(request.app.state, "installed_apps", None)
    if store is None:
        return JSONResponse({"error": "install store unavailable"}, status_code=503)
    await store.install(
        app_id,
        version=APP_VERSIONS.get(app_id, "1.0.0"),
        metadata={
            "kind": _FRONTEND_APP_KIND,
            "provenance": APP_PROVENANCE.get(app_id, "first-party"),
        },
    )
    return {"status": "installed", "app_id": app_id}


@router.post("/api/apps/optional/{app_id}/uninstall", dependencies=[Depends(require_admin)])
async def uninstall_optional_app(app_id: str, request: Request):
    """Remove an optional frontend app so it leaves the launcher again."""
    if app_id not in OPTIONAL_FRONTEND_APPS:
        return JSONResponse({"error": f"not an optional app: {app_id}"}, status_code=404)
    store = getattr(request.app.state, "installed_apps", None)
    if store is None:
        return JSONResponse({"error": "install store unavailable"}, status_code=503)
    await store.uninstall(app_id)
    return {"status": "uninstalled", "app_id": app_id}
