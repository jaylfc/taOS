from __future__ import annotations

import asyncio
import json
import logging
import math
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
ACCOUNT_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")

# `taos-llm start` normally returns in well under a minute. The FIRST start after
# a licence is accepted also fetches the model file (about 1 GB), which can take
# many minutes, so a start runs as a background job owned by the controller, not
# by the PUT request: the request returns quickly with a "starting" state and
# the panel polls GET for progress. FIRST_START_TIMEOUT is only the safety cap
# on that job (20 minutes covers 1 GB at about 1 Mbit/s); on expiry the helper
# is terminated and reaped so nothing is orphaned. PUT_WAIT is how long a PUT
# waits for a quick start (the common, already-downloaded case) before it
# answers 202. All are module constants so tests patch them instead of waiting.
START_TIMEOUT = 70.0
FIRST_START_TIMEOUT = 1200.0
PUT_WAIT = 3.0
# How long to wait for a terminated or killed helper to be reaped.
REAP_TIMEOUT = 5.0
# Shown for any failed start; the helper's own text goes in "details".
PLAIN_START_ERROR = (
    "taOS could not finish setting up the model. Try again, or open "
    "Settings > Software update to repair."
)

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
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            # wait_for only cancels our wait: the child keeps running as an
            # orphan (and would go on downloading). SIGTERM it (sudo relays
            # it to the helper) and reap it so nothing outlives the request.
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=REAP_TIMEOUT)
            except Exception:
                pass
            return 124, "helper timed out"
        finally:
            # Whatever ended our wait (timeout, an ignored SIGTERM, or our own
            # cancellation), a child that is still running is killed and reaped.
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=REAP_TIMEOUT)
                except BaseException:
                    pass
        return proc.returncode or 0, (out or b"").decode(errors="replace").strip()
    except FileNotFoundError:
        return 127, "helper not found"
    except Exception as exc:
        return 1, str(exc)


def _needs_download(metadata: dict) -> bool:
    """True when the model file is (or may be) still to be downloaded.

    Known from the model file: ``model_path`` in the metadata, else ``file``
    inside the metadata's own directory. When neither names a file, a declared
    ``partial_path`` is the evidence (a download is under way while it exists).
    With nothing declared at all the answer cannot be known, and the safe
    reading is "may download": cutting a real first download at 70 s is the
    failure this job exists to avoid.
    """
    model = metadata.get("model_path")
    if not isinstance(model, str) and isinstance(metadata.get("file"), str):
        model = str(METADATA_PATH.parent / metadata["file"])
    try:
        if isinstance(model, str):
            return not Path(model).exists()
        partial = metadata.get("partial_path")
        if isinstance(partial, str):
            return Path(partial).exists()
        return True
    except Exception:
        return True


async def _start_job(job: dict, store) -> None:
    """Record the outcome of the start on the job, whatever happens to it.

    A BaseException (CancelledError on shutdown) must still leave a failed
    result, or GET would read None and every poll would 500.
    """
    try:
        await _start_job_inner(job, store)
    except BaseException as exc:
        if job.get("result") is None:
            msg = str(exc) or type(exc).__name__
            job["result"] = {"ok": False, "error": msg, "details": msg}
        if not isinstance(exc, Exception):
            raise


async def _start_job_inner(job: dict, store) -> None:
    """Run `taos-llm start` to completion and record the outcome on the job."""
    try:
        # Only a start that may still download the model gets the long cap; a
        # hung later start must not hold the switch for 20 minutes.
        first_start = _needs_download(_read_metadata())
        rc, out = await _run_helper(
            ["start"], timeout=FIRST_START_TIMEOUT if first_start else START_TIMEOUT
        )
        if rc != 0:
            logger.error("offline model start failed (rc=%s): %s", rc, out)
            # rc 1 is the helper's own message; anything else is generic.
            text = out if rc == 1 and out else "failed to start offline model"
            job["result"] = {"ok": False, "error": text, "details": out or text}
            return
        try:
            status = json.loads(out)
        except Exception:
            status = {}
        await store.save_preference("user", PREF_NAMESPACE, {"enabled": True})
        job["result"] = {"ok": True, "body": {
            "status": "enabled",
            "running": status.get("running", True),
            "healthy": status.get("healthy", False),
            "model": status.get("model", "LFM3 1.7B"),
        }}
    except Exception as exc:  # never let the job die silently
        logger.exception("offline model start job crashed")
        job["result"] = {"ok": False, "error": str(exc), "details": str(exc)}


def _size_bytes(metadata: dict) -> int | None:
    """size_bytes as a positive int (floats accepted), else None."""
    v = metadata.get("size_bytes")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return int(v) if v > 0 else None


def _download_progress(metadata: dict) -> int | None:
    """Percent downloaded, or None when it cannot be known.

    Needs the metadata to carry ``size_bytes`` and ``partial_path`` (the file the
    helper downloads into) and the controller to be able to read that path.
    """
    try:
        total = _size_bytes(metadata) or 0
        partial = metadata.get("partial_path")
        if total <= 0 or not isinstance(partial, str):
            return None
        return max(0, min(99, int(Path(partial).stat().st_size * 100 / total)))
    except Exception:
        return None


def _job_state(job: dict | None, metadata: dict | None = None) -> str:
    if job is None:
        return "idle"
    if job["task"].done():
        return "idle" if (job["result"] or {}).get("ok") else "failed"
    metadata = metadata if metadata is not None else _read_metadata()
    if _download_progress(metadata) is not None:
        return "downloading"
    return "downloading" if _needs_download(metadata) else "starting"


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

    job = getattr(request.app.state, "offline_start", None)
    state = _job_state(job, metadata)
    start_error = None
    if state == "failed":
        res = job["result"] or {}
        start_error = {
            "message": PLAIN_START_ERROR,
            "details": res.get("details") or res.get("error") or "",
        }

    return {
        "state": state,
        "progress": _download_progress(metadata) if state == "downloading" else None,
        "size_bytes": _size_bytes(metadata),
        "start_error": start_error,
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
        job = getattr(request.app.state, "offline_start", None)
        if job is None or job["task"].done():
            job = {"task": None, "result": None}
            job["task"] = asyncio.create_task(_start_job(job, store))
            request.app.state.offline_start = job
        # asyncio.wait never cancels the task, so the job outlives this request.
        await asyncio.wait({job["task"]}, timeout=PUT_WAIT)
        if not job["task"].done():
            return JSONResponse({"status": "starting", "state": _job_state(job)}, status_code=202)
        res = job["result"] or {}
        if not res.get("ok"):
            return JSONResponse(
                {"error": res.get("error") or PLAIN_START_ERROR,
                 "details": res.get("details") or res.get("error") or ""},
                status_code=502,
            )
        return res.get("body") or {}
    else:
        job = getattr(request.app.state, "offline_start", None)
        if job is not None and not job["task"].done():
            return JSONResponse({"error": "the model is still starting"}, status_code=409)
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
        return JSONResponse({"error": msg, "details": (out or "").strip(), "exit_code": rc}, status_code=502)
    return {"accepted": True, "exit_code": rc, "message": out}
