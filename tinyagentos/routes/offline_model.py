from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

HELPER_PATH = Path(os.getenv("TAOS_LLM_HELPER", "/usr/local/sbin/taos-llm"))
METADATA_PATH = Path("/usr/share/taos/models/lfm3-1.7b.json")
PREF_NAMESPACE = "offline_model"
# The helper's own rule for --by; refusing here means a bad name never reaches it.
ACCOUNT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

router = APIRouter()


def _require_admin_session(request: Request) -> None:
    """403 unless the caller is a signed-in admin *session*.

    The host local token (``via == "local_token"``) and agent tokens
    (``via == "registry_jwt"``) are refused: flipping the offline model on or
    off is a user-visible, session-only admin action.
    """
    if (
        getattr(request.state, "via", None) != "session"
        or not getattr(request.state, "is_admin", False)
    ):
        raise HTTPException(status_code=403, detail="forbidden")


def _is_available() -> bool:
    return HELPER_PATH.exists() and METADATA_PATH.exists()


def _read_metadata() -> dict:
    try:
        with METADATA_PATH.open() as f:
            return json.load(f)
    except Exception:
        return {}


def _build_offline_model_entry() -> dict | None:
    """Build a routing table entry for the offline model if available and enabled.

    This is called from llm_gateway.resolve.routing_table to inject the
    offline model into the routing table when the user has enabled it.
    """
    if not _is_available():
        return None
    metadata = _read_metadata()
    name = metadata.get("name", "LFM3 1.7B")
    display_name = f"{name} (on this phone, offline)"
    return {
        "model_name": display_name,
        "litellm_params": {
            "model": "openai/offline-model",
            "api_base": "http://127.0.0.1:7835/v1",
        },
        "metadata": {
            "priority": 10,
            "backend_name": "offline-model",
            "backend_type": "offline",
            "offline": True,
            "enable_thinking": False,
        },
    }


async def _run_helper(args: list[str], timeout: float = 70.0) -> tuple[int, str]:
    """Run the taos-llm helper with the given args. Never uses shell.

    start/stop/accept need root and run through passwordless sudo; status runs as the
    service user without sudo.
    """
    cmd = [str(HELPER_PATH), *args]
    if args and args[0] in ("start", "stop", "accept"):
        cmd = ["sudo", "-n", str(HELPER_PATH), *args]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode or 0, (out or b"").decode(errors="replace").strip()
    except FileNotFoundError:
        return 127, "helper not found"
    except asyncio.TimeoutError:
        return 124, "helper timed out"
    except Exception as exc:
        return 1, str(exc)


async def _get_status() -> dict:
    rc, out = await _run_helper(["status"], timeout=10.0)
    if rc != 0:
        return {"running": False, "healthy": False, "model": "", "port": 7835}
    try:
        return json.loads(out)
    except Exception:
        return {"running": False, "healthy": False, "model": "", "port": 7835}


@router.get("/api/system/offline-model")
async def get_offline_model(request: Request):
    """Return offline model availability, preference, and runtime status."""
    available = _is_available()
    if not available:
        return {
            "available": False,
            "enabled": False,
            "running": False,
            "healthy": False,
            "model": "",
            "licence": "",
            "licence_version": "",
            "licence_accepted": False,
            "model_id": "",
            "sha256": "",
            "licence_note": "",
            "performance_note": "",
        }

    metadata = _read_metadata()
    status = await _get_status()

    store = getattr(request.app.state, "desktop_settings", None)
    enabled = False
    if store is not None:
        try:
            prefs = await store.get_preference("user", PREF_NAMESPACE) or {}
            enabled = bool(prefs.get("enabled", False))
        except Exception:
            pass

    model_name = metadata.get("name", "LFM3 1.7B")
    display_name = f"{model_name} (on this phone, offline)"

    return {
        "available": True,
        "enabled": enabled,
        "running": status.get("running", False),
        "healthy": status.get("healthy", False),
        "model": display_name,
        "licence": metadata.get("licence", ""),
        "licence_version": metadata.get("licence_version", ""),
        "licence_accepted": status.get("licence_accepted") is True,
        "model_id": metadata.get("id", ""),
        "sha256": metadata.get("sha256", ""),
        "licence_note": metadata.get("licence_note", ""),
        "performance_note": metadata.get("performance_note", ""),
    }


@router.put("/api/system/offline-model", dependencies=[Depends(_require_admin_session)])
async def set_offline_model(request: Request):
    """Enable or disable the offline model. Signed-in admin session only."""
    available = _is_available()
    if not available:
        return JSONResponse({"error": "offline model not available on this device"}, status_code=404)

    body = await request.json() if await request.body() else {}
    enabled = bool(body.get("enabled", False))

    store = getattr(request.app.state, "desktop_settings", None)
    if store is None:
        return JSONResponse({"error": "settings store unavailable"}, status_code=503)

    if enabled:
        rc, out = await _run_helper(["start"], timeout=70.0)
        if rc != 0:
            if rc == 1:
                # The helper's own message tells the admin what went wrong.
                return JSONResponse({"error": out or "failed to start offline model"}, status_code=502)
            logger.error("offline model start failed (rc=%s): %s", rc, out)
            return JSONResponse({"error": "failed to start offline model"}, status_code=502)
        try:
            status = json.loads(out)
        except Exception:
            status = {}
        await store.save_preference("user", PREF_NAMESPACE, {"enabled": True})
        return {
            "status": "enabled",
            "running": status.get("running", True),
            "healthy": status.get("healthy", False),
            "model": status.get("model", "LFM3 1.7B"),
        }
    else:
        rc, out = await _run_helper(["stop"], timeout=30.0)
        if rc != 0:
            logger.error("offline model stop failed (rc=%s): %s", rc, out)
            return JSONResponse({"error": out or "failed to stop offline model"}, status_code=502)
        await store.save_preference("user", PREF_NAMESPACE, {"enabled": False})
        try:
            status = json.loads(out) if out else {}
        except Exception:
            status = {}
        return {
            "status": "disabled",
            "running": status.get("running", False),
            "healthy": status.get("healthy", False),
            "model": "",
        }


@router.post("/api/system/offline-model/accept-licence", dependencies=[Depends(_require_admin_session)])
async def accept_offline_model_licence(request: Request):
    """Record the signed-in owner's acceptance of the model licence.

    Owner session only: an agent cannot accept on a person's behalf. The body
    must name the model and sha256 the person was shown; anything else is 409.
    """
    if not _is_available():
        return JSONResponse({"error": "offline model not available on this device"}, status_code=404)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    metadata = _read_metadata()
    mid, sha = metadata.get("id"), metadata.get("sha256")
    if (
        not isinstance(mid, str) or not mid
        or not isinstance(sha, str) or not sha
        or body.get("model_id") != mid
        or body.get("sha256") != sha
    ):
        return JSONResponse(
            {"error": "model_id or sha256 does not match the offline model on this device"},
            status_code=409,
        )

    auth = getattr(request.app.state, "auth", None)
    user = None
    if auth is not None:
        user = auth.session_user(
            request.cookies.get("taos_session", ""),
            user_agent=request.headers.get("user-agent", ""),
        )
    name = (user or {}).get("username")
    if not isinstance(name, str) or not ACCOUNT_NAME_RE.fullmatch(name):
        return JSONResponse(
            {"error": "account name is not valid for a licence record"}, status_code=400
        )

    licence = str(metadata.get("licence", ""))
    version = str(metadata.get("licence_version", ""))
    lic_store = getattr(request.app.state, "license_acceptances", None)
    if lic_store is None:
        return JSONResponse({"error": "licence record store unavailable"}, status_code=503)
    await lic_store.record_acceptance(
        user["id"], mid, f"{licence} {version}".strip(),
        license_name=licence, license_version=version,
        license_url=str(metadata.get("licence_url", "")), username=name,
    )

    rc, out = await _run_helper(["accept", "--by", name], timeout=30.0)
    if rc != 0:
        logger.error("offline model accept failed (rc=%s): %s", rc, out)
        # First line only: the full helper output goes to the log above.
        msg = (out or "").strip().splitlines()[0] if (out or "").strip() else "licence acceptance failed"
        if "sudo" in msg.lower():
            msg = f"sudo refused the licence helper: {msg}"
        return JSONResponse({"error": msg, "exit_code": rc}, status_code=502)
    return {"accepted": True, "exit_code": rc, "message": out}
