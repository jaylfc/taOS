"""Controller side of the root maintenance runner (taos-maint).

The controller runs as an unprivileged account and cannot change the host. A
root-owned runner (scripts/taos-maint, installed by scripts/install-maint.sh)
applies fixed maintenance steps that the project signed. This module can only
ASK the runner to look again: it drops an empty ``*.req`` file in the trigger
directory (systemd's taos-maint.path starts the runner) and reads the root-owned
status the runner writes. It passes no step name, path or argument.

Where there is no runner (older install, macOS, Docker, a user-level service)
``availability()`` says why, so the caller can show the right next step instead
of failing silently.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import platform
import re
import secrets
import time
from pathlib import Path

logger = logging.getLogger(__name__)

HELPER = Path("/usr/local/sbin/taos-maint")
STATE_DIR = Path("/var/lib/taos-maint")
CONF = Path("/etc/taos/maint/maint.conf")
WAIT_SECONDS = 900.0
POLL_SECONDS = 1.0


def _in_container() -> bool:
    return Path("/.dockerenv").exists() or bool(os.environ.get("container"))


def availability() -> dict:
    """{"mode": "ready"|"setup-needed"|"unsupported", "reason": str}"""
    if platform.system() != "Linux":
        return {"mode": "unsupported", "reason": "not Linux: the update runs as the owner's own account"}
    if _in_container():
        return {"mode": "unsupported", "reason": "container install: update by pulling the new image"}
    if not Path("/run/systemd/system").exists():
        return {"mode": "unsupported", "reason": "no systemd on this machine"}
    if HELPER.exists() and CONF.exists() and (STATE_DIR / "trigger").is_dir():
        return {"mode": "ready", "reason": ""}
    return {"mode": "setup-needed", "reason": "the maintenance runner is not installed on this machine"}


def _release_fingerprint(project_dir: Path | None = None) -> str | None:
    """The release key fingerprint this build ships (maint/release.fpr), if it is a real one."""
    base = project_dir or Path(__file__).resolve().parent.parent
    try:
        for line in (base / "maint" / "release.fpr").read_text().splitlines():
            line = line.strip().upper()
            if re.fullmatch(r"[0-9A-F]{40,64}", line):
                return line
    except OSError:
        pass
    return None


def setup_command(project_dir: Path | None = None) -> str:
    """The one command the machine owner runs once to turn automatic maintenance on.

    Pinned to the release tag of the version the owner is running (never a moving
    branch) and to that release's signing-key fingerprint: the installer refuses
    unless the key it fetched has exactly that fingerprint and that key validly
    signed the release's maintenance manifest, before it installs anything. It is
    fetched over TLS, so it does not depend on the files in the (service-writable)
    install directory.
    """
    from tinyagentos import __version__

    ref = f"v{__version__}"
    fpr = _release_fingerprint(project_dir)
    fpr_arg = f" --fpr {fpr}" if fpr else ""
    return (
        "curl -fsSL --proto '=https' --tlsv1.2 "
        f"https://raw.githubusercontent.com/jaylfc/taOS/{ref}/scripts/install-maint.sh "
        f"| sudo bash -s -- --fetch {ref}{fpr_arg}"
    )


def read_status() -> dict:
    try:
        return json.loads((STATE_DIR / "status.json").read_text())
    except (OSError, ValueError):
        return {}


def read_state() -> dict:
    try:
        return json.loads((STATE_DIR / "state.json").read_text())
    except (OSError, ValueError):
        return {}


def summary() -> dict:
    avail = availability()
    out = {**avail, "status": read_status(), "steps": read_state().get("steps", {})}
    if avail["mode"] == "setup-needed":
        out["setup_command"] = setup_command()
    return out


def _request() -> None:
    d = STATE_DIR / "trigger"
    fd = os.open(d / f"{secrets.token_hex(8)}.req", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
    os.close(fd)


async def run_pending(*, wait: float = WAIT_SECONDS) -> dict:
    """Ask the runner to apply pending signed steps and wait for its answer.

    Returns {"mode", "result", "steps", "detail"}; ``result`` is one of
    applied|nothing|failed|refused|error|timeout|unavailable. Never raises.
    """
    avail = availability()
    if avail["mode"] != "ready":
        return {"mode": avail["mode"], "result": "unavailable", "detail": avail["reason"], "steps": []}
    try:
        before = int(read_status().get("run_seq", 0))
        if os.geteuid() == 0 and HELPER.exists():  # root controller (legacy installer): no trigger needed
            proc = await asyncio.create_subprocess_exec(
                str(HELPER), "run-pending",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.wait(), timeout=wait)
        else:
            _request()
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            st = read_status()
            if int(st.get("run_seq", 0)) > before and st.get("state") == "idle":
                return {"mode": "ready", "result": st.get("result", "error"),
                        "detail": st.get("detail", ""), "steps": st.get("steps", [])}
            await asyncio.sleep(POLL_SECONDS)
        return {"mode": "ready", "result": "timeout", "detail": "the maintenance runner did not finish in time", "steps": []}
    except Exception as exc:  # the update must still complete
        logger.warning("maintenance trigger failed: %s", exc)
        return {"mode": "ready", "result": "error", "detail": str(exc), "steps": []}


def failure_text(report: dict) -> str | None:
    """Human text for a report that needs the owner's attention, else None."""
    result = report.get("result")
    if result in ("applied", "nothing", None) or report.get("mode") == "unsupported":
        return None
    if result == "unavailable":
        return (f"Automatic maintenance is not set up on this machine. Run once as the machine owner: "
                f"{setup_command()}")
    failed = [s for s in report.get("steps", []) if s.get("result") in ("failed", "refused")]
    bits = "; ".join(f"{s['id']}: {s.get('detail') or s['result']}"[:300] for s in failed) or report.get("detail", "")
    return f"A maintenance step did not finish ({result}). {bits}".strip()


def queue_stop_artifacts_refresh() -> dict:
    """Hand the root-owned stop-artifact refresh to the maintenance runner.

    The service user cannot write /usr/local/bin or /etc/systemd, so the update
    cannot refresh the installed stop script and no-drain drop-in itself. The
    root maintenance runner can: it applies the signed stop-artifacts-refresh
    step. This drops a trigger file (fire-and-forget; the runner is already
    asked to run pending steps after the update) and reports what happened.

    Returns {"queued": bool, "reason": str}. ``queued`` is True when the runner
    is available and was asked; ``reason`` says why not when it is not.
    """
    avail = availability()
    if avail["mode"] != "ready":
        return {"queued": False, "reason": avail["reason"]}
    try:
        _request()
        return {"queued": True, "reason": "asked the maintenance runner to refresh the stop files"}
    except OSError as exc:
        return {"queued": False, "reason": f"could not ask the maintenance runner: {exc}"}


def _blocked_by_permissions(problems: list[str]) -> bool:
    """True when every problem is a write-permission failure (the service-user
    case): the destinations are root-owned, so the refresh belongs to the root
    maintenance runner rather than a reported Permission denied."""
    return bool(problems) and all(
        "Permission denied" in p or "not writable" in p or "Errno 13" in p
        for p in problems
    )


def handoff_blocked_refresh(result):
    """When a StopRefresh failed only on write permissions, replace its
    problems with the maintenance-runner handoff message (in place) and return it.
    The runner uses the signed step stop-artifacts-refresh, with its own copies.

    ``result`` is a tinyagentos.routes.settings.StopRefresh; typed loosely to
    avoid a circular import. No-op when the refresh did not fail on permissions, and
    for a per-user install: the root step looks after the system unit only.
    """
    if result.scope == "user" or not _blocked_by_permissions(result.problems):
        return result
    handoff = queue_stop_artifacts_refresh()
    if handoff["queued"]:
        result.problems = [
            "the stop files are root-owned; queued for the maintenance runner "
            f"({handoff['reason']})"
        ]
    else:
        result.problems = [
            "the stop files are root-owned and could not be refreshed: "
            f"{handoff['reason']}"
        ]
    return result
