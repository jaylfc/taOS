from __future__ import annotations

import asyncio
import contextlib
import logging
import shlex
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
import ipaddress

import httpx

from tinyagentos.cluster_update import git
from tinyagentos.memory_health import (
    _health_commit,
    _verify_running,
    _commits_equal,
    _go_back,
)
from tinyagentos.run_command import run_capture as _run_capture

logger = logging.getLogger(__name__)

_PIP_TIMEOUT = 900.0

@dataclass
class Found:
    folder: Path
    python: str | None
    restart_argv: list[str]

@dataclass
class Skip:
    reason: str
    notify: bool = False
    error: bool = False

def _is_local_url(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        return False
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False

def _pyproject_name(folder: Path) -> str | None:
    try:
        import tomllib
        name = tomllib.loads((folder / "pyproject.toml").read_text()).get("project", {}).get("name")
        return name if isinstance(name, str) else None
    except Exception:
        return None

def _parse_execstart(text: str) -> str | None:
    for line in text.splitlines():
        if not line.startswith("ExecStart="):
            continue
        val = line[len("ExecStart="):]
        marker = "argv[]="
        pos = val.find(marker)
        if pos < 0:
            continue
        rest = val[pos + len(marker):]
        end = rest.find(" ;")
        argv_str = (rest if end < 0 else rest[:end]).strip()
        if not argv_str:
            continue
        try:
            parts = shlex.split(argv_str)
        except ValueError:
            parts = argv_str.split()
        return parts[0] if parts else None
    return None

async def _sudo_restart_allowed() -> bool:
    rc, _ = await _run_capture(["sudo", "-n", "-l", "systemctl", "restart", "taosmd"], timeout=10.0)
    return rc == 0

async def _service_python_dir(python: str) -> Path | None:
    rc, out = await _run_capture(
        [python, "-I", "-c", "import taosmd,os;print(os.path.dirname(os.path.dirname(os.path.abspath(taosmd.__file__))))"],
        timeout=30.0,
    )
    if rc != 0:
        return None
    line = out.strip().splitlines()[-1].strip() if out.strip() else ""
    p = Path(line) if line else None
    return p if p and p.is_absolute() else None

def _valid_source_dir(folder: Path) -> bool:
    return (folder / ".git").exists() and _pyproject_name(folder) == "taosmd"

async def find_local(config) -> Found | Skip:
    memory_url = (getattr(config, "memory_url", "") or "").strip()
    if not _is_local_url(memory_url):
        return Skip("memory_url is not local; the memory service runs on another machine and is updated there.", notify=False)
    configured_dir = (getattr(config, "taosmd_dir", "") or "").strip()
    configured_cmd = (getattr(config, "taosmd_restart_cmd", "") or "").strip()
    if configured_dir:
        folder = Path(configured_dir)
        if not (folder / ".git").exists():
            return Skip(f"taosmd_dir {str(folder)!r} is not a git checkout", notify=False, error=True)
        try:
            restart_argv = shlex.split(configured_cmd)
        except ValueError as exc:
            return Skip(f"taosmd_restart_cmd is not parseable shell syntax: {exc}", notify=False, error=True)
        if not restart_argv:
            return Skip("taosmd_dir is set but taosmd_restart_cmd is not; refusing a pull the running service would never load", notify=False, error=True)
        return Found(folder=folder, python=None, restart_argv=restart_argv)
    rc, out = await _run_capture(["systemctl", "show", "taosmd", "-p", "LoadState", "-p", "ExecStart"], timeout=10.0)
    if rc != 0 or "LoadState=loaded" not in out:
        return Skip("There is no memory service on this machine. (taosmd_dir not configured)", notify=False)
    exe = _parse_execstart(out)
    if not exe or not Path(exe).is_absolute() or not Path(exe).exists():
        return Skip("The memory service folder could not be found.", notify=True)
    folder = await _service_python_dir(exe)
    if folder is None or not _valid_source_dir(folder):
        return Skip("The memory service was not installed from its source folder.", notify=True)
    if not await _sudo_restart_allowed():
        return Skip("The memory service could not be restarted by taOS.", notify=True)
    return Found(folder=folder, python=exe, restart_argv=["sudo", "-n", "systemctl", "restart", "taosmd"])

async def announce_taosmd_restart(text: str) -> bool:
    from tinyagentos.routes.a2a_bus import _bus_url
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(f"{_bus_url()}/a2a/send", json={"from": "system", "thread": "build", "body": text})
            resp.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("taOSmd restart announcement failed: %s", exc)
        return False

async def _announce_restart() -> bool:
    return await announce_taosmd_restart("SYSTEM: taOSmd updating to latest via Settings-update; the A2A bus restarts momentarily and SSE subscribers must reconnect.")

async def _dirty_worktree(folder: Path) -> str | None:
    rc, out = await git.run(folder, "status", "--porcelain", "--untracked-files=no")
    if rc == 0 and out.strip():
        return "The memory service folder has local changes. Update it by hand first."
    rc2, _ = await git.run(folder, "symbolic-ref", "-q", "HEAD")
    if rc2 != 0:
        rc3, _ = await git.run(folder, "rev-parse", "--verify", "-q", "HEAD")
        if rc3 == 0:
            return "The memory service folder is not on a branch. Update it by hand first."
    return None

async def _restart(argv: list[str], cwd: Path) -> tuple[int, str]:
    return await _run_capture(argv, cwd=str(cwd), timeout=120.0)

async def _notify(request, message: str) -> None:
    notif = getattr(request.app.state, "notifications", None)
    if notif is None:
        return
    try:
        await notif.archive_by_source_ref("system.memory-update", "memory-update")
        await notif.add(title="Memory service update needs attention", message=message, level="warning",
                        source="system.memory-update", data={"request_id": "memory-update"})
    except Exception:
        logger.exception("could not record the memory update notification")

async def _clear_notice(request) -> None:
    notif = getattr(request.app.state, "notifications", None)
    if notif is None:
        return
    try:
        await notif.archive_by_source_ref("system.memory-update", "memory-update")
    except Exception:
        pass

async def update_local_taosmd(request, commit: str | None = None) -> dict:
    found = await find_local(request.app.state.config)
    if isinstance(found, Skip):
        if found.notify:
            await _notify(request, found.reason)
        if found.error:
            return {"error": found.reason}
        return {"skipped": found.reason}
    folder = found.folder
    async with git.turn(folder):
        problem = await _dirty_worktree(folder)
        if problem:
            await _notify(request, problem)
            return {"error": problem}
        old_rc, old_out = await git.run(folder, "rev-parse", "HEAD")
        old = old_out.strip() if old_rc == 0 else ""
        if not git.COMMIT.match(old or ""):
            msg = "The current commit of the memory service could not be determined, so there is no way back; refusing to update."
            await _notify(request, msg)
            return {"error": msg}
        restarted = False
        packages_started = False

        async def back() -> tuple[bool, str]:
            return await _go_back(request, folder, old, restart_argv=found.restart_argv, python=found.python,
                                  packages_started=packages_started, restarted=restarted)

        async def give_up(msg: str) -> dict:
            try:
                restored, words = await back()
            except Exception:  # noqa: BLE001
                logger.exception("the way back of the memory update failed")
                restored, words = False, "The old version could not be put back."
            await _notify(request, f"{msg} {words}")
            return {"error": f"{msg} {words}", "restored": restored, "commit": old}

        try:
            pull = ["git", "pull", "--ff-only"]
            if commit:
                pull = ["git", "merge", "--ff-only", commit]
            rc, out = await _run_capture(pull, cwd=str(folder), helpers_too=True, timeout=300.0)
            if rc != 0:
                msg = f"taOSmd git pull failed: {out.strip()[-1500:]}"
                await _notify(request, msg)
                return {"error": msg}
            pulled = out.strip()[-1500:]
            new_rc, new_out = await git.run(folder, "rev-parse", "HEAD")
            new = new_out.strip()
            if new_rc != 0 or not git.COMMIT.match(new):
                raise RuntimeError("the new version cannot be read")
            if new == old:
                client = getattr(request.app.state, "http_client", None)
                if client is None:
                    msg = "the memory service could not be asked"
                    await _notify(request, msg)
                    return {"error": msg}
                ok, running, _ = await _health_commit(client, request.app.state.config.memory_url)
                # A healthy service that does not say its version is left alone, or every press would restart it.
                if ok and (running is None or _commits_equal(running, new)):
                    await _clear_notice(request)
                    return {"updated": False, "current": True, "commit": new, "restarted": False}
            if found.python:
                packages_started = True   # from here on a failure may leave a mix of old and new packages
                rc, out = await _run_capture([found.python, "-m", "pip", "install", "-q", "--no-cache-dir", "-e", f"{folder}[onnx,registry]"], cwd=str(folder), timeout=_PIP_TIMEOUT)
                if rc != 0:
                    return await give_up(f"The memory service packages could not be installed: {out.strip()[-800:]}")
                rc, out = await _run_capture([found.python, "-m", "pip", "check"], cwd=str(folder), timeout=120.0)
                if rc != 0:
                    return await give_up(f"The memory service packages do not match: {out.strip()[-800:]}")
            await _announce_restart()
            restarted = True   # before the command: cut off in the middle, the service may be down or new
            rc, out = await _restart(found.restart_argv, folder)
            if rc != 0:
                return await give_up(f"taOSmd restart command failed (rc {rc}): {out.strip()[-1500:]}")
            reason = await _verify_running(request, new)
            if reason is not None:
                return await give_up(f"taOSmd update verification FAILED: {reason}")
            await _clear_notice(request)
            return {"updated": True, "commit": new, "restarted": True, "announced": True, "output": pulled}
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await back()
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("memory update failed")
            return await give_up(f"The memory service could not be updated: {exc}")
