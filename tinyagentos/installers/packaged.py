"""Docker, pip, npm and remote installs for the Store routes.

Docker and pip are imported inside the function that calls them so tests can
patch ``tinyagentos.installers.docker_installer.DockerInstaller`` and
``tinyagentos.installers.pip_installer.PipInstaller`` at those modules.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

_PACKAGED = ("docker", "pip", "npm", "remote")
_WITH_APP_DIR = ("docker", "pip", "npm")


def apps_dir_for(request) -> Path | None:
    apps_dir = getattr(request.app.state, "apps_dir", None)
    if apps_dir is None:
        data_dir = getattr(request.app.state, "data_dir", None)
        if data_dir is not None:
            apps_dir = Path(data_dir) / "apps"
    return apps_dir


async def require_model_drives(request: Request) -> None:
    """Refuse (409) to uninstall a model while a models drive is missing.

    A route dependency, so it stops the Store before it marks anything
    uninstalled: copies may be on the missing drive.
    """
    from tinyagentos.installers.model_paths import model_roots
    from tinyagentos.storage import connected

    try:
        app_id = (await request.json()).get("app_id")
    except (ValueError, AttributeError):
        return  # the route's own validation answers a bad body
    manifest = request.app.state.registry.get(app_id) if app_id else None
    if getattr(manifest, "type", None) != "model":
        return
    try:
        await asyncio.to_thread(connected.require, *model_roots())
    except connected.DriveNotConnected as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def installer_kwargs(request, method: str) -> dict:
    """Pass the data-dir app folder into installers that write one.

    pip, docker and npm share that folder so uninstall removes the directory
    install created. Other methods take no extra kwargs.
    """
    if method not in _WITH_APP_DIR:
        return {}
    apps_dir = apps_dir_for(request)
    if apps_dir is None:
        return {}
    return {"apps_dir": apps_dir}


def _legacy_apps_dir() -> Path:
    """The pre-migration install folder.

    Before installers took an ``apps_dir`` kwarg, v1 docker/pip installs went
    to ``<install root>/apps`` (the installer default, e.g.
    ``Path(__file__).parents[2] / "apps"`` inside ``tinyagentos/installers/``).
    New installs use ``<data_dir>/apps``; the documented update procedure does
    not migrate the old folder, so an existing v1 install still lives there.
    """
    import tinyagentos.installers.docker_installer as docker_installer

    return Path(docker_installer.__file__).resolve().parents[2] / "apps"


def resolve_uninstall_apps_dir(request, app_id: str) -> Path | None:
    """The apps folder that actually holds *app_id*, for uninstall.

    Prefers the current ``<data_dir>/apps``; falls back to the legacy
    ``<install root>/apps`` so a v1 install is stopped and removed instead of
    being reported uninstalled while its container keeps running (CodeRabbit
    PR #4878 store.py:565). Returns None when neither holds the app.
    """
    apps_dir = apps_dir_for(request)
    if apps_dir is not None and (apps_dir / app_id).exists():
        return apps_dir
    legacy = _legacy_apps_dir()
    if (legacy / app_id).exists():
        return legacy
    return None


def installer_kwargs_for_uninstall(request, method: str, app_id: str) -> dict:
    """``installer_kwargs`` for uninstall, preferring the folder that holds the app.

    A v1 install lives in the legacy ``<install root>/apps``, not the current
    ``<data_dir>/apps``; without this the uninstall builds an installer pointed
    at the empty new folder, finds no compose file, skips ``docker compose
    down`` and reports success while the container keeps running (CodeRabbit
    PR #4878 store.py:565).
    """
    resolved = resolve_uninstall_apps_dir(request, app_id)
    if resolved is not None:
        return {"apps_dir": resolved}
    return installer_kwargs(request, method)


async def register_store_plugin_with_rollback(request, manifest, result, installer):
    """Register a Store plugin, rolling the installed files back on failure.

    Returns a 500 JSONResponse when registration fails, else None. The
    rollback removes an orphaned install that later installs would otherwise
    refuse with "already installed" (CodeRabbit PR #4878 store.py:432).
    Best-effort: a failed rollback never masks the registration error.
    """
    reg_err = await register_store_plugin(request, manifest, result)
    if not reg_err:
        return None
    try:
        await installer.uninstall(manifest.id)
    except Exception:  # noqa: BLE001
        logger.warning("rollback failed for %s", manifest.id, exc_info=True)
    return JSONResponse({"error": reg_err}, status_code=500)


async def run_packaged_install(request, app_id: str, backend: str, install_config: dict):
    """Run a packaged installer.

    Returns None when ``backend`` is not one of these methods, a JSONResponse
    when the install failed, or the installer's success dict.
    """
    if backend not in _PACKAGED:
        return None
    apps_dir = apps_dir_for(request)
    try:
        if backend == "docker":
            from tinyagentos.installers.docker_installer import DockerInstaller

            installer = DockerInstaller(apps_dir=apps_dir)
        elif backend == "pip":
            from tinyagentos.installers.pip_installer import PipInstaller

            installer = PipInstaller(apps_dir=apps_dir)
        elif backend == "npm":
            from tinyagentos.installers.npm_installer import NpmInstaller

            installer = NpmInstaller(apps_dir=apps_dir)
        else:
            from tinyagentos.installers.remote_installer import RemoteInstaller

            installer = RemoteInstaller()
        inst_result = await installer.install(app_id, install_config)
    except (FileNotFoundError, ImportError) as exc:
        return JSONResponse(
            {"error": f"{backend} not available on this controller: {exc}"},
            status_code=500,
        )
    except (OSError, RuntimeError) as exc:
        logger.exception("_legacy_install: %s installer raised", backend)
        return JSONResponse({"error": f"{backend} install failed: {exc}"}, status_code=500)
    if not isinstance(inst_result, dict) or not inst_result.get("success"):
        detail = (
            inst_result.get("error", f"{backend} install failed")
            if isinstance(inst_result, dict)
            else f"{backend} install failed"
        )
        status = inst_result.get("status_code", 500) if isinstance(inst_result, dict) else 500
        if not isinstance(status, int) or not 400 <= status <= 599:
            status = 500
        return JSONResponse({"error": detail}, status_code=status)
    if backend == "docker":
        refused = await _start_docker(installer, app_id)
        if refused is not None:
            return refused
    return inst_result


async def _start_docker(installer, app_id: str):
    try:
        start_result = await installer.start(app_id)
        if not start_result.get("success"):
            detail = start_result.get("output", "") or start_result.get("error", "")
            logger.error(
                "_legacy_install: docker compose up failed for %s: %s",
                app_id,
                detail[:500],
            )
            return JSONResponse(
                {
                    "ok": False,
                    "error": (
                        f"App container failed to start: {detail[:200] or 'unknown error'}. "
                        "Port conflict or image error, check logs."
                    ),
                },
                status_code=500,
            )
    except (FileNotFoundError, OSError, RuntimeError) as exc:
        logger.error("_legacy_install: docker compose up raised for %s: %s", app_id, exc)
        return JSONResponse(
            {
                "ok": False,
                "error": (f"App container failed to start: {exc}. Port conflict or image error, check logs."),
            },
            status_code=500,
        )
    return None


async def register_store_plugin(request, manifest, result) -> str | None:
    """Record a Store plugin in the MCP table. Returns an error string on failure.

    Skips when the MCP store is missing or not opened yet, so service and
    model installs that never init it keep working. npm supplies ``cmd``;
    remote supplies ``url``; other methods register an empty config.
    """
    mcp_store = getattr(request.app.state, "mcp_store", None)
    if mcp_store is None or getattr(mcp_store, "_db", None) is None:
        return None
    config = {}
    if isinstance(result, dict) and isinstance(result.get("mcp_config"), dict):
        config = result["mcp_config"]
    try:
        await mcp_store.register_server(
            manifest.id,
            getattr(manifest, "version", "") or "",
            _plugin_transport(manifest, result),
            config,
        )
    except Exception as exc:
        logger.exception("register_store_plugin failed for %s", getattr(manifest, "id", ""))
        return f"plugin registration failed: {exc}"
    return None


def _plugin_transport(manifest, result) -> str:
    if isinstance(result, dict):
        transport = result.get("transport")
        if isinstance(transport, str) and transport:
            return transport
    install = getattr(manifest, "install", None) or {}
    if isinstance(install, dict):
        transport = install.get("transport")
        if isinstance(transport, str) and transport:
            return transport
    return "stdio"
