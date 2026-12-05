from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import require_admin
from tinyagentos.cluster import backend_services
from tinyagentos.restart_orchestrator import write_pending_restart

logger = logging.getLogger(__name__)

# Restart/shutdown triggers are gated per handler (admin or host local token,
# see tinyagentos.auth_context.require_admin) rather than at router level:
# prepare-shutdown must also accept the loopback stop hook, and the status read
# stays open.
router = APIRouter()

# Seconds to wait for `launchctl bootstrap` of the one-shot reload helper
# before killing it and falling through to the execv fallback.
LAUNCHCTL_BOOTSTRAP_TIMEOUT = 15


def _require_admin_or_loopback(request: Request) -> None:
    """Gate for the shutdown drain: the loopback systemd stop hook (no session,
    ``via == "loopback"`` stamped by AuthMiddleware) or an admin/local-token
    caller. A remote non-admin member session drains every agent otherwise.
    """
    if getattr(request.state, "via", None) == "loopback":
        return
    require_admin(request)


# The graceful-stop script (scripts/taos-graceful-stop.sh) calls
# prepare-shutdown on every controller stop, including the restart that follows
# an in-app update. A machine that still has the old unit and the old script
# drains agents on that restart, and the unprivileged controller cannot always
# repair those files. So the controller decides, server side: while it is
# restarting for an update (apply_update, set_update_channel and the restart
# route mark it), prepare-shutdown skips the drain UNLESS systemd has a real
# shutdown job queued. The mark lives in this process only; _do_restart clears
# it when the restart did not happen, and a new process starts without it.
_SHUTDOWN_JOB_RE = re.compile(r"\b(shutdown|reboot|halt|poweroff|kexec)\.target\b")


def mark_restarting_for_update(app_state) -> None:
    app_state._restarting_for_update = True


def clear_restarting_for_update(app_state) -> None:
    app_state._restarting_for_update = False


async def _shutdown_job_queued() -> bool | None:
    """Is a shutdown/reboot/halt/poweroff/kexec job queued in systemd right now?

    Asked fresh on every call (the answer changes with the machine, so it is
    never cached). True or False when systemd answered; None when it could not
    be asked, which the caller must treat as unknown, never as "no".
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            "systemctl", "list-jobs", "--no-pager", "--no-legend",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        logger.warning("prepare-shutdown: cannot run systemctl list-jobs: %s", exc)
        return None
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=10.0)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        logger.warning("prepare-shutdown: systemctl list-jobs timed out")
        return None
    if proc.returncode != 0:
        logger.warning("prepare-shutdown: systemctl list-jobs exited %s", proc.returncode)
        return None
    return bool(_SHUTDOWN_JOB_RE.search(out.decode(errors="replace")))


@router.post("/api/system/prepare-shutdown", dependencies=[Depends(_require_admin_or_loopback)])
async def prepare_shutdown(request: Request):
    """Gracefully prepare all agents for shutdown. Used by systemd stop hook."""
    orchestrator = getattr(request.app.state, "orchestrator", None)
    if orchestrator is None:
        return JSONResponse({"error": "orchestrator not available"}, status_code=503)
    if getattr(request.app.state, "_restarting_for_update", False):
        # A restart for an update drains nothing; only a real shutdown job
        # (or an answer we could not get) keeps the drain.
        if await _shutdown_job_queued() is False:
            return {
                "status": "ready",
                "report": {},
                "drain_skipped": "controller restarting for an update; no shutdown job queued",
            }
    report = await orchestrator.prepare("all", "system-shutdown")
    return {"status": "ready", "report": report}


@router.post("/api/system/restart/prepare", dependencies=[Depends(require_admin)])
async def prepare_restart(request: Request):
    """Restart just the controller process. Admin or host local token only.

    Agents run independently and stay up across a controller restart, so
    there's nothing to drain -- the restart is a ~5s uvicorn bounce.
    Framework-side retry/backoff (tracked separately) covers the brief window
    where controller-bound calls fail.
    """
    # Record target SHA so the boot-time check can confirm the update took.
    auto_updater = getattr(request.app.state, "auto_updater", None)
    target_sha = ""
    if auto_updater is not None:
        try:
            target_sha = await auto_updater._current_commit()
        except Exception:
            pass
    if target_sha:
        write_pending_restart(target_sha)

    orchestrator = getattr(request.app.state, "orchestrator", None)
    if orchestrator is not None:
        orchestrator._status = {
            "phase": "restarting",
            "reason": "update",
            "started_at": int(__import__("time").time()),
            "agents": {},
        }

    mark_restarting_for_update(request.app.state)
    asyncio.create_task(_do_restart(request.app.state))
    return {"status": "restarting"}


async def _do_restart(app_state) -> None:
    try:
        await asyncio.sleep(2)

        notif = getattr(app_state, "notifications", None)

        async def _emit_fail(msg: str) -> None:
            if notif:
                await notif.add(
                    title="Couldn't auto-restart — please restart manually",
                    message=msg,
                    level="error",
                    source="system.lifecycle",
                )

        # 1. systemd
        if os.environ.get("INVOCATION_ID") or os.path.exists("/run/systemd/system"):
            for svc in ("taos.service", "tinyagentos.service"):
                for scope_args in (["systemctl", "--user", "is-active", svc], ["systemctl", "is-active", svc]):
                    try:
                        proc = await asyncio.create_subprocess_exec(
                            *scope_args,
                            stdout=asyncio.subprocess.DEVNULL,
                            stderr=asyncio.subprocess.DEVNULL,
                        )
                        await proc.wait()
                        if proc.returncode == 0:
                            restart_args = (
                                ["systemctl", "--user", "restart", svc]
                                if "--user" in scope_args
                                else ["systemctl", "restart", svc]
                            )
                            restart_proc = await asyncio.create_subprocess_exec(
                                *restart_args,
                                stdout=asyncio.subprocess.DEVNULL,
                                stderr=asyncio.subprocess.DEVNULL,
                            )
                            await restart_proc.wait()
                            if restart_proc.returncode == 0:
                                # systemctl restart succeeded — it will kill and
                                # relaunch us; exit cleanly so the new invocation
                                # starts fresh under the same systemd unit.
                                os._exit(0)
                            # systemctl restart failed (e.g. interactive auth required).
                            # Fall through to os._exit so systemd's Restart=always
                            # picks us back up with the updated code on disk.
                            os._exit(1)
                    except Exception:
                        pass

        # 2. Docker — exit non-zero so the container restart policy relaunches
        # us on the new code (#203). `always`/`unless-stopped` restart on any
        # exit, but `on-failure` only fires on a non-zero code; exiting 0 there
        # would leave the updated container stopped.
        if os.path.exists("/.dockerenv"):
            os._exit(1)

        # 2b. Darwin launchd helper bootstrap
        if sys.platform == "darwin":
            from tinyagentos.launchd_migration import (
                HELPER_PLIST_PATH,
                clear_pending_launchd_reload,
                read_pending_launchd_reload,
            )
            if read_pending_launchd_reload():
                proc = None
                try:
                    proc = await asyncio.create_subprocess_exec(
                        "launchctl",
                        "bootstrap",
                        f"gui/{os.getuid()}",
                        str(HELPER_PLIST_PATH),
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    # launchctl can hang (a stuck launchd job, a wedged
                    # launchd.lock). Without a timeout the execv fallback below is
                    # never reached and the restart silently stalls.
                    await asyncio.wait_for(
                        proc.communicate(), timeout=LAUNCHCTL_BOOTSTRAP_TIMEOUT
                    )
                    if proc.returncode == 0:
                        clear_pending_launchd_reload()
                        os._exit(0)
                except asyncio.TimeoutError:
                    logger.warning(
                        "launchd helper bootstrap timed out after %ss, killing pid",
                        LAUNCHCTL_BOOTSTRAP_TIMEOUT,
                    )
                    if proc is not None:
                        try:
                            proc.kill()
                            await proc.wait()
                        except Exception:
                            pass
                except Exception:
                    pass
                if notif:
                    await notif.add(
                        title="Launchd reload helper failed",
                        message="New launch settings will apply after the next login.",
                        level="warning",
                        source="system.lifecycle",
                    )

        # 3. execv (no service manager — replace ourselves in-place)
        try:
            os.execv(sys.executable, [sys.executable, "-m", "tinyagentos"] + sys.argv[1:])
        except Exception as exc:
            await _emit_fail(str(exc))
    finally:
        # Every way the restart works ends this process (os._exit or execv),
        # so getting here means it did not happen: the controller keeps
        # running and must drain on its next real stop.
        clear_restarting_for_update(app_state)


@router.post("/api/system/drain", dependencies=[Depends(_require_admin_or_loopback)])
async def drain_controller(request: Request):
    """Switch the controller into draining ahead of a restart.

    Admin or host local token (the same gate as prepare-shutdown), plus the
    loopback systemd stop hook.  While draining, new non-exempt requests are
    refused with 503 + Retry-After: 2 and ``{"reason": "draining"}``; the drain
    and health routes keep answering.  In-flight requests finish normally.
    Persists until the process restarts; there is no un-drain because the
    controller is expected to be bounced right after draining.
    """
    state = request.app.state
    state._draining = True
    state._drain_since = time.monotonic()
    return {"status": "draining"}


@router.get("/api/system/drain", dependencies=[Depends(_require_admin_or_loopback)])
async def drain_status(request: Request):
    """Report drain state: {draining, in_flight, oldest_s}."""
    state = request.app.state
    starts = getattr(state, "_drain_starts", None) or []
    now = time.monotonic()
    oldest_s = max(0.0, now - min(starts)) if starts else 0.0
    return {
        "draining": bool(getattr(state, "_draining", False)),
        "in_flight": int(getattr(state, "_drain_in_flight", 0)),
        "oldest_s": oldest_s,
    }


# Core AI backends taOS manages as systemd services that have NO store manifest
# (installed by install-server.sh, not via the store): qmd, the shared model
# provider. Store-installed managed backends (rkllama and any future NPU/GPU
# runtime) are discovered from their catalog manifests instead
# (lifecycle.auto_manage), so new managed backends join #1743 recovery
# automatically without editing this list. The controller itself is deliberately
# NOT here -- bouncing it is the separate /api/system/restart/prepare path.
# Value is the preferred systemctl scope for scope resolution.
CORE_MANAGED_UNITS: dict[str, str] = {"qmd.service": "system"}


def _catalog_root(request: Request) -> Path:
    """Locate the app-catalog root the same way the app wires the registry."""
    registry = getattr(request.app.state, "registry", None)
    catalog_dir = getattr(registry, "catalog_dir", None)
    if catalog_dir is not None:
        return Path(catalog_dir)
    return Path(__file__).resolve().parent.parent.parent / "app-catalog"


async def _managed_ai_units(request: Request) -> list[tuple[str, str | None]]:
    """Return (unit, prefer_scope) for every managed AI backend installed here.

    The target set for #1743 recovery is the core-managed units (no store
    manifest) unioned with the store-declared managed backends
    (lifecycle.auto_manage in their catalog manifest), then narrowed to units
    whose systemd file actually exists on THIS node. A backend that has migrated
    to another cluster node is skipped rather than reported as a spurious
    failure, and a newly installed managed backend is picked up with no code
    change. Membership is resolved with ``systemctl cat`` (via
    ``backend_services.unit_state``) so a dead/crashed unit -- exactly what
    recovery targets -- still counts as installed.
    """
    prefer: dict[str, str | None] = dict(CORE_MANAGED_UNITS)
    try:
        for mb in backend_services.load_managed_backends(_catalog_root(request)):
            prefer.setdefault(mb.unit, mb.scope)
    except Exception:  # pragma: no cover - defensive
        logger.exception("failed to load managed backends from catalog")

    async def _installed(unit: str, scope: str | None):
        state = await backend_services.unit_state(unit, scope)
        return (unit, scope) if state.get("installed") else None

    checks = await asyncio.gather(*(_installed(u, s) for u, s in prefer.items()))
    return [c for c in checks if c is not None]


@router.post("/api/system/ai-stack/restart", dependencies=[Depends(require_admin)])
async def restart_ai_stack(request: Request):
    """Restart the local AI inference stack -- issue #1743.

    A recovery action for edge devices where a model stalls (endless NPU
    generation, unresponsive inference) while the controller itself stays up.
    Restarts the managed backend services without bouncing the controller or
    agents. The target set is derived from the managed-backend contract (core
    units plus store manifests) and narrowed to backends actually installed on
    this node, so it stays correct as backends are added or migrated across
    cluster nodes. Admin (or host local token) only. Fails soft per service so a
    partial recovery still reports what was restarted. Units are restarted
    concurrently so worst-case latency is one unit's timeout, not their sum.
    """
    targets = await _managed_ai_units(request)
    if not targets:
        return {
            "status": "noop",
            "restarted": [],
            "failed": [],
            "results": [],
            "detail": "no managed AI backends installed on this node",
        }

    results = list(await asyncio.gather(
        *(backend_services.service_action(unit, "restart", prefer)
          for unit, prefer in targets)
    ))
    restarted = [r["unit"] for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    return {
        "status": "ok" if restarted and not failed else "partial" if restarted else "failed",
        "restarted": restarted,
        "failed": failed,
        "results": results,
    }


@router.post("/api/system/hardware/refresh")
async def hardware_refresh(request: Request):
    """Re-probe hardware and update the cached profile.

    Useful when the user has installed new drivers or hardware (e.g. vulkan-tools)
    and wants taOS to pick up the change without a full restart. The new logic in
    get_hardware_profile already re-probes on every startup; this endpoint provides
    a self-service path between restarts.
    """
    from tinyagentos.hardware import get_hardware_profile

    data_dir = getattr(request.app.state, "data_dir", None)
    if data_dir is None:
        return JSONResponse({"error": "data_dir not available"}, status_code=503)

    cache_path = data_dir / "hardware.json"
    if cache_path.exists():
        cache_path.unlink()

    profile = get_hardware_profile(cache_path)
    request.app.state.hardware_profile = profile

    data = asdict(profile)
    data["profile_id"] = profile.profile_id
    return data


@router.get("/api/system/restart/status")
async def restart_status(request: Request):
    """Return current orchestrator phase and per-agent status."""
    orchestrator = getattr(request.app.state, "orchestrator", None)
    if orchestrator is None:
        return JSONResponse({"error": "orchestrator not available"}, status_code=503)
    return orchestrator.get_status()


# --- Session mode (phone/kiosk devices only) --------------------------------
#
# On a handset running taOS as its shell (postmarketOS + Plasma Mobile), the
# device can be in one of two graphical sessions:
#   * "kiosk"  — taos-kiosk.service: a Wayland compositor running taOS
#                full-screen, so the phone looks like it boots into taOS;
#   * "plasma" — plasma-mobile.service: the stock KDE phone shell.
# The two units Conflict with each other, so switching is ONE `systemctl start`
# and systemd stops the other side for us.
#
# Privilege comes from a polkit rule scoped to exactly these two units (see
# taOSmobile pmos/kiosk/etc/50-taos-session.rules), NOT from sudo — the controller
# runs as the unprivileged `taos` user and must not be able to manage arbitrary
# system services just to offer a UI toggle.
#
# AVAILABILITY IS THE DEVICE GATE. A taOS handset has BOTH taos-kiosk.service
# (the taOS shell) AND plasma-mobile.service (the Plasma Mobile fallback). A
# desk runs the kiosk unit only, so `available: false` there and the frontend
# hides the app rather than shipping a button that cannot work. This is
# deliberately a capability probe, not a hardcoded device list.

_SESSION_UNITS = {"kiosk": "taos-kiosk.service", "plasma": "plasma-mobile.service"}


async def _systemctl(*args: str) -> tuple[int, str]:
    """Run systemctl and return (rc, combined output). Never raises."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "systemctl", *args,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=20)
        return proc.returncode or 0, (out or b"").decode(errors="replace").strip()
    except FileNotFoundError:
        return 127, "systemctl not found"
    except asyncio.TimeoutError:
        return 124, "systemctl timed out"
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)


async def _session_mode_state() -> dict:
    kiosk_rc, kiosk_state = await _systemctl("is-active", _SESSION_UNITS["kiosk"])
    # `is-active` exits non-zero for inactive units, so the OUTPUT is the signal
    # and rc is not. An unknown unit reports "inactive" too, so availability is
    # probed separately with `cat`, which fails only when the unit is absent.
    kiosk_cat_rc, _ = await _systemctl("cat", _SESSION_UNITS["kiosk"])
    plasma_cat_rc, _ = await _systemctl("cat", _SESSION_UNITS["plasma"])
    available = kiosk_cat_rc == 0 and plasma_cat_rc == 0
    _, plasma_state = await _systemctl("is-active", _SESSION_UNITS["plasma"])
    if kiosk_state == "active":
        current = "kiosk"
    elif plasma_state == "active":
        current = "plasma"
    else:
        current = "unknown"
    return {
        "available": available,
        "current": current,
        "kiosk": kiosk_state,
        "plasma": plasma_state,
    }


@router.get("/api/system/session-mode")
async def get_session_mode():
    """Report which graphical session is running, and whether this device can
    switch at all. Open to any authenticated caller: it is a read of local
    service state that the UI needs before deciding to render the control."""
    return await _session_mode_state()


@router.get("/api/system/local-desktop", dependencies=[Depends(require_admin)])
async def get_local_desktop():
    """Report the local desktop state: available, enabled, and active based on
    taos-kiosk.service systemd unit state.

    Reads via `systemctl cat`, `systemctl is-enabled`, and `systemctl is-active`.
    Admin only.  Unit absent => all false (is-enabled/is-active are NOT called).
    enabled/active may be null if systemctl times out or is missing.
    """
    # availability: unit must exist (cat succeeds)
    cat_rc, _ = await _systemctl("cat", "taos-kiosk.service")
    if cat_rc == 1:
        return {"available": False, "enabled": False, "active": False}
    if cat_rc != 0:
        return JSONResponse(
            {"error": "systemctl_failed", "rc": cat_rc}, status_code=503
        )

    # enabled: is-enabled output must be exactly "enabled"
    en_rc, en_out = await _systemctl("is-enabled", "taos-kiosk.service")
    if en_rc in (124, 127):
        enabled = None
    else:
        enabled = en_rc == 0 and en_out.strip() == "enabled"

    # active: is-active output must be exactly "active"
    ac_rc, ac_out = await _systemctl("is-active", "taos-kiosk.service")
    if ac_rc in (124, 127):
        active = None
    else:
        active = ac_rc == 0 and ac_out.strip() == "active"

    return {"available": True, "enabled": enabled, "active": active}


@router.post("/api/system/session-mode", dependencies=[Depends(require_admin)])
async def set_session_mode(request: Request):
    """Switch the device between the taOS kiosk and Plasma Mobile.

    Admin only — this replaces what is on the user's screen.
    """
    body = await request.json() if await request.body() else {}
    mode = (body or {}).get("mode", "")
    if mode not in _SESSION_UNITS:
        return JSONResponse(
            {"error": f"mode must be one of {sorted(_SESSION_UNITS)}"}, status_code=400,
        )
    state = await _session_mode_state()
    if not state["available"]:
        return JSONResponse(
            {"error": "this device has no taOS kiosk session installed"}, status_code=404,
        )
    # Starting the target stops the other: the units Conflict. Doing it as two
    # jobs (stop-then-start) would leave a window with NO session on screen.
    rc, out = await _systemctl("start", _SESSION_UNITS[mode])
    if rc != 0:
        logger.warning("session-mode switch to %s failed rc=%s: %s", mode, rc, out)
        return JSONResponse(
            {"error": "switch failed", "detail": out or f"rc={rc}"}, status_code=500,
        )
    return {"ok": True, "mode": mode}


# --- Device location (phone/kiosk devices only) ------------------------------
#
# On a taOS handset, taos-locationd (taOSmobile pmos/kiosk/bin/taos-locationd)
# keeps the modem's GNSS engine on and atomically rewrites
# /run/taos-location/location.json with the latest fix. The directory is a
# systemd RuntimeDirectory (root:taos 0750), so it exists only while the daemon
# runs: that is the device gate, a single stat with no modem call, so every
# other host answers immediately with available=false. The file itself is
# absent until the first fix ever.
#
# The fix is PERSONAL DATA. It is read from the runtime file only, never
# cached, and never logged at any level. A file that is unreadable, oversized
# or malformed is reported as "no fix", never as a server error.

_LOCATION_DIR = Path("/run/taos-location")
_LOCATION_FILE = _LOCATION_DIR / "location.json"
_LOCATION_MAX_AGE_S = 1800
_LOCATION_MAX_BYTES = 4096
_LOCATION_FUTURE_SKEW_S = 60


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _read_location_fix(now: datetime) -> tuple[dict | None, int | None]:
    """Return (fix, age_s) from the runtime file, (None, None) when unusable."""
    try:
        with _LOCATION_FILE.open("rb") as fh:
            raw = fh.read(_LOCATION_MAX_BYTES + 1)
    except OSError:
        return None, None
    if len(raw) > _LOCATION_MAX_BYTES:
        return None, None
    try:
        data = json.loads(raw)
    except ValueError:
        return None, None
    if not isinstance(data, dict):
        return None, None
    lat, lon, acc = data.get("lat"), data.get("lon"), data.get("accuracy_m")
    if not (_is_number(lat) and -90 <= lat <= 90 and _is_number(lon) and -180 <= lon <= 180):
        return None, None
    if acc is not None and not _is_number(acc):
        return None, None
    fix_utc = data.get("fix_utc")
    if not isinstance(fix_utc, str):
        return None, None
    try:
        taken = datetime.fromisoformat(fix_utc.replace("Z", "+00:00"))
    except ValueError:
        return None, None
    if taken.tzinfo is None:
        return None, None
    age = (now - taken).total_seconds()
    if age < -_LOCATION_FUTURE_SKEW_S:
        return None, None
    age_s = max(0, int(age))
    fix = {
        "lat": lat,
        "lon": lon,
        "accuracy_m": acc,
        "fix_utc": fix_utc,
        "source": data.get("source") if isinstance(data.get("source"), str) else None,
    }
    return fix, age_s


def _location_state(now: datetime | None = None) -> dict:
    if not _LOCATION_DIR.is_dir():
        return {"available": False, "fix": None, "age_s": None}
    fix, age_s = _read_location_fix(now or datetime.now(timezone.utc))
    if fix is not None and age_s > _LOCATION_MAX_AGE_S:
        fix = None
    return {"available": True, "fix": fix, "age_s": age_s}


@router.get("/api/system/location")
async def get_location():
    """Latest GPS fix of this device, if it has a location daemon. Open to any
    signed-in user, like session-mode: the UI needs it to default the weather
    location. Never exposed to the agent API, never logged."""
    return _location_state()
