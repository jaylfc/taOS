"""First-run setup API (first-run setup slice 1).

Design: /var/lib/taos-quickfix/inbox/first-run-setup-20261209.md. The taOS Setup
Qt app and the `taos-setup --tui` fallback drive first-run setup over these routes
so an agent can drive setup on a person's behalf (agent parity: every step has an
/api/setup/... route).

The routes are reachable ONLY during first boot (before the install has an owner
account), the same window the existing /auth/setup route serves. Once setup is
complete the install has a session-gated surface and these routes answer 409, so
the exemption is first-boot-only (see auth_middleware._is_first_run_exempt).

Slice 1 covers:
  GET  /api/setup/first-run        -> first-run state (mode, completion, machine name)
  POST /api/setup/first-run/mode   -> choose "controller" or "join"
  POST /api/setup/first-run/join   -> pair against a controller (host[:port] reachability)
  POST /api/setup/first-run/complete -> finish (create local owner account, mark done)

Rules this router keeps (design "Rules this design must keep"):
 - First install = controller; a joining machine never runs a second controller.
 - Every host port from the safe range 30000-32767.
 - No secrets, accounts, hostnames or IPs baked into the ISO.
 - Agent parity: every step has an API.
"""
from __future__ import annotations

import socket
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.first_boot import is_first_boot, mark_setup_complete
from tinyagentos.first_run_store import first_run_store_for

router = APIRouter()

# Safe host-port range (design rule). The controller's own port lives in this
# range on a taOS install; a join target's port must too.
SAFE_PORT_MIN = 30000
SAFE_PORT_MAX = 32767

_VALID_MODES = ("controller", "join")


def _data_dir(request: Request):
    return request.app.state.data_dir


def _store(request: Request):
    return first_run_store_for(request.app)


def _is_first_boot(request: Request) -> bool:
    """True while this install has no owner account yet (the setup window)."""
    auth_mgr = getattr(request.app.state, "auth", None)
    if auth_mgr is not None:
        # The single gate every onboarding path consults (auth.is_configured).
        # is_first_boot() reads the .setup_complete marker; combine both so a
        # marker-less install with an account (or vice versa) is handled.
        return not auth_mgr.is_configured() or is_first_boot(_data_dir(request))
    return is_first_boot(_data_dir(request))


def _safe_port(port: int) -> bool:
    return SAFE_PORT_MIN <= port <= SAFE_PORT_MAX


def _reachable(host: str, port: int, timeout: float = 2.0) -> bool:
    """TCP reachability probe for a join target. No secrets, no payload."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, socket.timeout):
        return False


@router.get("/api/setup/first-run")
async def first_run_state(request: Request):
    """Current first-run state: the Step 1 choice, completion, machine name."""
    store = _store(request)
    state = store.get()
    return JSONResponse({
        "complete": not _is_first_boot(request),
        "mode": state["mode"],
        "machine_name": state["machine_name"],
        "joined_host": state["joined_host"],
        "safe_port_range": [SAFE_PORT_MIN, SAFE_PORT_MAX],
    })


@router.post("/api/setup/first-run/mode")
async def first_run_set_mode(request: Request):
    """Step 1: choose what this machine is - a new controller, or a join."""
    if not _is_first_boot(request):
        return JSONResponse({"error": "setup already complete"}, status_code=409)
    body = await request.json()
    mode = (body.get("mode") or "").strip()
    if mode not in _VALID_MODES:
        return JSONResponse(
            {"error": f"mode must be one of {list(_VALID_MODES)}"},
            status_code=400,
        )
    store = _store(request)
    state = store.set_mode(mode)
    return JSONResponse({"ok": True, "mode": state["mode"]})


@router.post("/api/setup/first-run/join")
async def first_run_join(request: Request):
    """Step 2b: pair this machine against an existing controller.

    Accepts host[:port] (or host + port). Validates the port is in the safe
    range and that the target is reachable before recording the join. The actual
    PIN pairing rides the existing cluster pairing (announce/claim); this route
    records the target and reports reachability so the Setup app can proceed.
    """
    if not _is_first_boot(request):
        return JSONResponse({"error": "setup already complete"}, status_code=409)
    body = await request.json()
    host = (body.get("host") or "").strip()
    port = body.get("port")
    # host[:port] form
    if not host and (body.get("address") or "").strip():
        address = body["address"].strip()
        parsed = urlparse(f"//{address}")
        host = parsed.hostname or ""
        port = parsed.port
    if not host:
        return JSONResponse({"error": "host is required"}, status_code=400)
    if port is None:
        port = SAFE_PORT_MIN  # default to the safe-range floor when omitted
    try:
        port = int(port)
    except (TypeError, ValueError):
        return JSONResponse({"error": "port must be an integer"}, status_code=400)
    if not _safe_port(port):
        return JSONResponse(
            {"error": f"port must be in the safe range {SAFE_PORT_MIN}-{SAFE_PORT_MAX}"},
            status_code=400,
        )
    if not _reachable(host, port):
        return JSONResponse(
            {"error": f"controller at {host}:{port} is not reachable"},
            status_code=424,
        )
    store = _store(request)
    store.set_mode("join")
    store.set_joined_host(f"{host}:{port}")
    return JSONResponse({"ok": True, "joined_host": f"{host}:{port}", "mode": "join"})


@router.post("/api/setup/first-run/complete")
async def first_run_complete(request: Request):
    """Finish setup: create the local owner account, mark first boot done.

    This is the slice-1 local-only path ("Continue without taOSgo"). It creates
    the owner account on THIS controller (username + password), records the
    machine name, and marks first boot complete so the shell starts. A joining
    machine does not create a controller account (it pairs instead).
    """
    if not _is_first_boot(request):
        return JSONResponse({"error": "setup already complete"}, status_code=409)
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    machine_name = (body.get("machine_name") or "").strip()

    store = _store(request)
    mode = store.get()["mode"]

    if mode == "join":
        # A joining machine never runs a second controller and does not create a
        # local owner account here; it pairs against the controller (cluster
        # pairing). Completing a join just marks the machine name and done.
        if not machine_name:
            return JSONResponse({"error": "machine_name is required"}, status_code=400)
        store.set_machine_name(machine_name)
        mark_setup_complete(_data_dir(request))
        return JSONResponse({"ok": True, "mode": "join", "machine_name": machine_name})

    # controller (or unset): create the local owner account on this controller.
    if not username:
        return JSONResponse({"error": "username is required"}, status_code=400)
    if not password or len(password) < 8:
        return JSONResponse(
            {"error": "password must be at least 8 characters"},
            status_code=400,
        )
    auth_mgr = request.app.state.auth
    try:
        auth_mgr.setup_user(username, username, "", password)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if machine_name:
        store.set_machine_name(machine_name)
    store.mark_completed(machine_name or username)
    mark_setup_complete(_data_dir(request))
    return JSONResponse({"ok": True, "mode": "controller", "machine_name": machine_name or username})