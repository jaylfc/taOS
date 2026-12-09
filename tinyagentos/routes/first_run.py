"""First-run setup API (first-run setup slice 1).

Design: /var/lib/taos-quickfix/inbox/first-run-setup-20261209.md. The taOS Setup
Qt app and the `taos-setup --tui` fallback drive first-run setup over these routes
so an agent can drive setup on a person's behalf (agent parity: every step has an
/api/setup/... route).

The routes are CONSOLE-ONLY (fix round item 1, lead msg 10052): only a loopback
client (127.0.0.1 / ::1, the immediate TCP peer - never X-Forwarded-For) may call
them, before AND after setup completes, so a device on the LAN can never drive
first-run setup (for example POST join to an attacker's controller). The auth
middleware refuses a non-loopback caller with 403; a loopback caller reaches the
route, which serves it during first boot and answers 409 once setup is complete.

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

import os
import socket
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_middleware import _is_loopback_client
from tinyagentos.first_boot import is_first_boot, mark_setup_complete
from tinyagentos.first_run_store import first_run_store_for
from tinyagentos.setup_mode import leave_setup_mode

router = APIRouter()

# Safe host-port range (design rule). The controller's own port lives in this
# range on a taOS install; a join target's port must too.
SAFE_PORT_MIN = 30000
SAFE_PORT_MAX = 32767

_VALID_MODES = ("controller", "join")


def _first_run_marker_path() -> Path:
    """The first-run marker file the session's autostart gate reads.

    Fix round item 3 (lead msg 10052): the session (taos-shell-session) checks
    for /var/lib/taos/first-run-pending; present = first run incomplete = launch
    taos-setup, absent = setup done = never launch. First boot creates the marker
    (taos-firstboot.sh); completing setup removes it here. The path is
    env-overridable (TAOS_FIRST_RUN_MARKER) so tests can point it at a temp file.
    """
    return Path(os.environ.get("TAOS_FIRST_RUN_MARKER", "/var/lib/taos/first-run-pending"))


def _remove_first_run_marker() -> None:
    """Remove the first-run marker so the wizard never launches again (best-effort).

    A missing marker is not an error (a normal install that never ran first boot).
    A failure to remove it is recorded but never breaks the completed setup: the
    person finishes setup either way, and a stale marker only means the wizard
    may open once more at the next login (harmless, and it re-checks completion).
    """
    try:
        _first_run_marker_path().unlink(missing_ok=True)
    except OSError:
        pass


def _require_local(request: Request):
    """Refuse a first-run call that did not come from the machine's own console.

    Fix round item 1 (lead msg 10052): until setup completes the first-run
    surface must not be reachable from the LAN, or any device on it could call
    /api/setup/first-run/* (for example POST join to an attacker's controller
    and take the machine over). The gate is the immediate TCP peer being
    loopback (127.0.0.1 / ::1); X-Forwarded-For is never consulted, so a remote
    caller cannot spoof loopback with a header. Returns a 403 response for a
    non-loopback caller, None when the caller is local.

    This is defense in depth: the auth middleware already stops a non-loopback
    caller from reaching these routes during first boot, and the route answers
    403 here too so the surface stays closed even if the middleware exemption
    ever changes.
    """
    if not _is_loopback_client(request):
        return JSONResponse(
            {"error": "first-run setup is console-only (loopback callers only)"},
            status_code=403,
        )
    return None

# The mDNS service type the controller publisher advertises (mdns_publisher.py)
# and the instance-name shape a taOS controller takes (taos or taos-xxxx, per
# _HOSTNAME_PATTERN in mdns_publisher.py). Discovery browses the published type
# and keeps only the taOS instances.
_DISCOVERY_SERVICE_TYPE = "_http._tcp.local."
_DISCOVERY_TIMEOUT_S = 3.0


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


def _is_taos_instance(name: str) -> bool:
    """True for a taOS controller instance name (taos or taos-xxxx, per the
    publisher's _HOSTNAME_PATTERN). Anything else on the LAN is ignored."""
    import re
    return bool(re.match(r"^taos(-[a-z0-9]{4})?$", name.split(".")[0].lower()))


async def _browse_controllers(timeout: float = _DISCOVERY_TIMEOUT_S) -> list:
    """Browse the LAN for taOS controllers over mDNS.

    Returns a list of {name, host, port, taos} dicts, one per taOS instance
    found. Never raises: a host with no multicast, no zeroconf, or nothing to
    find gets an empty list (the Setup app then falls back to the advanced
    address field). The browse is bounded by `timeout` so a dead network does
    not hang the route.
    """
    try:
        import asyncio
        from zeroconf.asyncio import AsyncZeroconf, AsyncServiceBrowser
    except ImportError:
        return []

    found: list = []

    class _Listener:
        def add_service(self, zc, type_, name):
            info = zc.get_service_info(type_, name)
            if info is None:
                return
            instance = name.split(".")[0]
            if not _is_taos_instance(instance):
                return
            try:
                host = info.server or (info.parsed_server or "")
            except Exception:
                host = ""
            found.append({
                "name": instance,
                "host": host,
                "port": info.port,
                "taos": True,
            })

        def remove_service(self, zc, type_, name):
            pass

        def update_service(self, zc, type_, name):
            pass

    azc = None
    try:
        azc = AsyncZeroconf()
        browser = AsyncServiceBrowser(azc.zeroconf, _DISCOVERY_SERVICE_TYPE, _Listener())
        await asyncio.sleep(timeout)
        browser.cancel()
    except Exception:
        pass
    finally:
        if azc is not None:
            try:
                await azc.async_close()
            except Exception:
                pass
    return found


@router.get("/api/setup/first-run")
async def first_run_state(request: Request):
    """Current first-run state: the Step 1 choice, completion, machine name."""
    denied = _require_local(request)
    if denied is not None:
        return denied
    if not _is_first_boot(request):
        return JSONResponse({"error": "setup already complete"}, status_code=409)
    store = _store(request)
    state = store.get()
    return JSONResponse({
        "complete": False,
        "mode": state["mode"],
        "machine_name": state["machine_name"],
        "joined_host": state["joined_host"],
        "safe_port_range": [SAFE_PORT_MIN, SAFE_PORT_MAX],
    })


@router.get("/api/setup/first-run/discover")
async def first_run_discover(request: Request):
    """Step 2b: controllers found on the LAN through mDNS (design: 'Find a
    controller: show controllers found on the LAN through mDNS (#4567)').

    The browse is bounded; a host with no multicast or nothing to find gets an
    empty list and the Setup app falls back to the advanced address field. The
    safe port range travels with the answer so the app can validate a pick.
    """
    denied = _require_local(request)
    if denied is not None:
        return denied
    if not _is_first_boot(request):
        return JSONResponse({"error": "setup already complete"}, status_code=409)
    controllers = await _browse_controllers()
    return JSONResponse({
        "controllers": controllers,
        "safe_port_range": [SAFE_PORT_MIN, SAFE_PORT_MAX],
    })


@router.post("/api/setup/first-run/mode")
async def first_run_set_mode(request: Request):
    """Step 1: choose what this machine is - a new controller, or a join."""
    denied = _require_local(request)
    if denied is not None:
        return denied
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
    denied = _require_local(request)
    if denied is not None:
        return denied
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
    # a full url (http://host:port), which is what the Setup app sends when it
    # picks a discovered controller or types an address with a scheme
    if not host and (body.get("url") or "").strip():
        parsed = urlparse(body["url"].strip())
        host = parsed.hostname or ""
        if parsed.port is not None:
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
    denied = _require_local(request)
    if denied is not None:
        return denied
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
        # Fix round item 3 (lead msg 10052): remove the first-run marker so the
        # session's autostart gate never launches the wizard again.
        _remove_first_run_marker()
        # Fix round item 2 (lead msg 10052): leave setup mode. A join stops and
        # disables the controller (a joining machine never runs a second one).
        transition = leave_setup_mode("join")
        request.app.state.first_run_transition = transition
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
    # Fix round item 3 (lead msg 10052): remove the first-run marker so the
    # session's autostart gate never launches the wizard again.
    _remove_first_run_marker()
    # Fix round item 2 (lead msg 10052): leave setup mode. A controller restarts
    # the controller so it comes back up in normal mode (normal bind + enabled).
    transition = leave_setup_mode("controller")
    request.app.state.first_run_transition = transition
    return JSONResponse({"ok": True, "mode": "controller", "machine_name": machine_name or username})