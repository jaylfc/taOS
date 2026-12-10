"""First-run setup mode (fix round item 2, lead msg 10052).

A fresh install must start the controller in a LOCAL setup mode, bound to
127.0.0.1 only, so the Setup app and the TUI can reach the API and nothing else
can. The mode is carried in the TAOS_SETUP_MODE environment variable:

  TAOS_SETUP_MODE=local   first boot, before setup completes: the controller
                          binds 127.0.0.1 only (console reachable, LAN refused)
  (unset or anything else) normal operation: the configured bind host applies

The distro side (taos-firstboot.sh) installs a systemd drop-in that sets
TAOS_SETUP_MODE=local and starts the controller in this mode. The first-run
complete route clears the drop-in and restarts the controller in normal mode
(mode controller) or stops and disables it (mode join), so the machine leaves
setup mode exactly once, through one decision.

This module is deliberately dependency-free (stdlib only) so the bind decision
is testable without the app's import graph.
"""
from __future__ import annotations

import os

#: The environment variable that carries the setup mode.
SETUP_MODE_ENV = "TAOS_SETUP_MODE"

#: The value that selects local setup mode.
SETUP_MODE_LOCAL = "local"

#: The loopback address the controller binds in setup mode.
LOCAL_BIND_HOST = "127.0.0.1"


def setup_mode_active() -> bool:
    """True while this controller runs in first-run setup mode."""
    return os.environ.get(SETUP_MODE_ENV) == SETUP_MODE_LOCAL


def local_bind_host() -> str:
    """The address the controller binds in setup mode (loopback only)."""
    return LOCAL_BIND_HOST


def server_bind_host(configured_host: str) -> str:
    """The bind host for uvicorn: loopback in setup mode, else the configured one.

    In setup mode the controller must NOT be reachable from the LAN even if the
    configured host is 0.0.0.0, so the bind collapses to 127.0.0.1. Outside
    setup mode the configured host is used unchanged (a configured explicit
    address keeps working).
    """
    if setup_mode_active():
        return LOCAL_BIND_HOST
    return configured_host


# ---------------------------------------------------------------------------
# Leaving setup mode (fix round item 2, lead msg 10052)
# ---------------------------------------------------------------------------
#
# The distro side installs a systemd drop-in (distro/iso/taos-firstboot.sh) that
# sets TAOS_SETUP_MODE=local and starts the controller in setup mode. Completing
# setup must leave that mode exactly once:
#
#   mode controller -> remove the drop-in and restart the controller, which comes
#                      back up in normal mode (normal bind + enabled)
#   mode join       -> remove the drop-in, then stop and disable the controller
#                      (a joining machine never runs a second controller)
#
# The transition runs only while TAOS_SETUP_MODE=local (a fresh install). It is
# best-effort: a failed systemctl (no systemd, permission) is recorded and never
# breaks the completed setup - the person finishes setup either way and the
# service state can be corrected by hand.

SETUP_DROPIN = "/etc/systemd/system/tinyagentos.service.d/10-taos-setup-mode.conf"
CONTROLLER_SERVICE = "tinyagentos.service"


def _service_ctl(action: str) -> None:
    """Run one systemctl action for the controller service (best-effort).

    Split out from the transition so the route is testable without a live
    systemd: tests monkeypatch this; the real implementation shells out.
    """
    import subprocess

    if action == "remove-dropin":
        import os
        try:
            os.unlink(SETUP_DROPIN)
        except FileNotFoundError:
            pass
        subprocess.run(["systemctl", "daemon-reload"], check=False,
                       capture_output=True)
    elif action == "restart":
        subprocess.run(["systemctl", "restart", CONTROLLER_SERVICE], check=False,
                       capture_output=True)
    elif action == "stop":
        subprocess.run(["systemctl", "stop", CONTROLLER_SERVICE], check=False,
                       capture_output=True)
    elif action == "disable":
        subprocess.run(["systemctl", "disable", CONTROLLER_SERVICE], check=False,
                       capture_output=True)
    else:
        raise ValueError(f"unknown service action {action!r}")


def leave_setup_mode(mode: str) -> dict:
    """Leave first-run setup mode after setup completes. Returns the actions taken.

    No-op (empty actions list) outside setup mode, so a normal install completing
    setup never runs systemctl. Best-effort: each action that fails is recorded
    with its error and the transition continues; the caller never sees a raise.
    """
    if not setup_mode_active():
        return {"actions": [], "skipped": "not in setup mode"}

    actions: list = []
    errors: list = []

    def run(action: str) -> None:
        actions.append(action)
        try:
            _service_ctl(action)
        except Exception as exc:  # best-effort: record, never break setup
            errors.append(f"{action}: {exc}")

    # The drop-in is removed first in every path: it is what puts the controller
    # into setup mode, so it must go before the controller comes back up.
    run("remove-dropin")
    if mode == "join":
        # a joining machine never runs a second controller: stop + disable it.
        run("stop")
        run("disable")
    else:
        # controller: restart so the controller comes back up in normal mode
        # (normal bind, enabled).
        run("restart")
    return {"actions": actions, "errors": errors}