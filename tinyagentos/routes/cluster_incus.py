"""Worker incus enrolment and agent-access routes.

Moved out of ``routes/cluster.py`` (which sits at its file-size ratchet).
Registered by ``routes/cluster_group.py`` with the cluster router.
"""
from __future__ import annotations

import asyncio
import logging
import re
import subprocess

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import require_admin
from tinyagentos.cluster.worker_auth import _HMACError, require_worker_hmac
from tinyagentos.containers import remote_scoped

logger = logging.getLogger(__name__)

router = APIRouter()


class IncusEnrollRequest(BaseModel):
    incus_url: str
    token: str = ""
    # Set by a worker whose key is limited to one incus project.
    incus_project: str | None = None
    # With incus_project: only report whether that enrolment already works.
    check_only: bool = False


@router.post("/api/cluster/workers/{name}/incus-enroll")
async def incus_enroll(request: Request, name: str, body: IncusEnrollRequest):
    """Wire a registered worker's incus daemon into the controller's remote list.

    The worker installer calls this after completing ``POST /api/cluster/workers``.
    It adds the worker's incus HTTPS endpoint as a named remote on the controller
    so LXC services can be deployed to it without any manual incus configuration.

    Returns ``{"ok": true}`` on success or ``{"ok": false, "error": "..."}`` on
    failure. 404 when the worker is not yet registered.

    HMAC-gated like register/heartbeat: the worker signs the request with its
    pairing key (see tinyagentos.worker.enroll), so an unauthenticated caller
    cannot enrol an arbitrary incus remote.
    """
    # HMAC gate — only the paired worker may enrol its own incus daemon.
    try:
        await require_worker_hmac(request)
    except _HMACError as exc:
        return exc.response
    if getattr(request.state, "hmac_worker_name", None) != name:
        return JSONResponse(
            {"error": "Worker name in header does not match path"},
            status_code=403,
        )

    from urllib.parse import urlparse

    import tinyagentos.containers as containers

    cluster = request.app.state.cluster_manager
    worker = cluster.get_worker(name)
    if not worker:
        return JSONResponse({"error": f"Worker '{name}' not registered"}, status_code=404)

    # Validate that incus_url's hostname matches the worker's registered address
    # to prevent a confused/malicious worker from enrolling an arbitrary remote.
    try:
        incus_host = urlparse(body.incus_url).hostname or ""
        worker_host = urlparse(worker.url).hostname or ""
        if incus_host != worker_host:
            return JSONResponse(
                {
                    "error": (
                        f"incus_url host {incus_host!r} does not match "
                        f"registered worker address {worker_host!r}"
                    )
                },
                status_code=400,
            )
    except Exception as exc:
        return JSONResponse({"error": f"invalid incus_url: {exc}"}, status_code=400)

    project = body.incus_project
    if project is not None:
        if project == "default" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", project):
            return JSONResponse({"error": f"invalid incus_project {project!r}"}, status_code=400)
        if body.check_only:
            return {
                "ok": True,
                "enrolled": await remote_scoped.is_enrolled(name, body.incus_url, project),
                "client_fingerprint": remote_scoped.client_fingerprint(),
            }
    if not body.token:
        return JSONResponse({"error": "token is required"}, status_code=400)

    try:
        if project is not None:
            result = await remote_scoped.add(name, body.incus_url, body.token, project)
        else:
            result = await containers.remote_add(name, body.incus_url, token=body.token)
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    if result["success"] and project is not None:
        # No worker LXC exists on a project-limited host: nothing else to check.
        return {"ok": True}
    if result["success"]:
        # Verify the worker LXC was launched with security.privileged=true and
        # security.nesting=true. If either is missing, mark the worker as
        # degraded so the cluster UI surfaces the warning. Don't fail the enroll
        # itself — registration is already complete.
        try:
            info_proc = await asyncio.to_thread(
                subprocess.run,
                ["incus", "info", "taos-worker", "--remote", name],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if info_proc.returncode == 0:
                privileged = "security.privileged: \"true\"" in info_proc.stdout
                nesting = "security.nesting: \"true\"" in info_proc.stdout
                if not (privileged and nesting):
                    worker.degraded = True
                    missing = []
                    if not privileged:
                        missing.append("security.privileged=true")
                    if not nesting:
                        missing.append("security.nesting=true")
                    worker.degraded_reason = (
                        f"worker LXC missing {', '.join(missing)}; "
                        "nested incus operations may fail"
                    )
                    logger.warning("worker %s degraded: %s", name, worker.degraded_reason)
            # If incus info fails (returncode != 0), don't flag — could just be that
            # the worker is at incus-only state without the LXC yet (during initial
            # enrollment). Worth a debug log only.
        except Exception as exc:
            logger.warning("could not verify worker LXC privilege for %s: %s", name, exc)
        return {"ok": True}
    return JSONResponse({"ok": False, "error": result["output"]}, status_code=500)


@router.get("/api/cluster/workers/{name}/agent-access", dependencies=[Depends(require_admin)])
async def worker_agent_access(request: Request, name: str):
    """Whether taOS can run agents on this worker, or why not."""
    if not request.app.state.cluster_manager.get_worker(name):
        return JSONResponse({"error": f"Worker '{name}' not found"}, status_code=404)
    return await remote_scoped.agent_access(name)
