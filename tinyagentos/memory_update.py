from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse
import ipaddress

import httpx

from tinyagentos.cluster_update import git
from tinyagentos.memory_health import (
    _health_commit,
    _verify_running,
    _commits_equal,
    reads_expected,
    _freeze_lines,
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
    none_found: bool = False


class DiscoveryError(RuntimeError):
    pass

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

def _parse_execstart(text: str) -> list[str]:
    """The command of the service, from what `systemctl show` says about ExecStart."""
    for line in text.splitlines():
        if not line.startswith("ExecStart=") or "argv[]=" not in line:
            continue
        said = line.split("argv[]=", 1)[1].split(" ;", 1)[0].strip()
        try:
            return shlex.split(said)
        except ValueError:
            return said.split()
    return []

def _module_folder(argv: list[str], text: str) -> Path | None:
    """The working folder of a service started with `python -m taosmd`, when the program is in it.

    `-m` puts the working folder in front of installed packages, so this one runs, installed or not.
    """
    if "taosmd" not in [then for flag, then in zip(argv, argv[1:]) if flag == "-m"]:
        return None
    # Python's own -I and -P, also joined as in -sI, keep the working folder off the import path (-E does not).
    if any(re.fullmatch(r"-[bBdEiIOPqRsSuvx]+", a) and set("IP") & set(a) for a in argv[1:argv.index("-m")]):
        return None
    said = [line.split("=", 1)[1].lstrip("!-") for line in text.splitlines() if line.startswith("WorkingDirectory=")]
    folder = Path(said[0]) if said and said[0].startswith("/") else None
    return folder if folder and _valid_source_dir(folder) and (folder / "taosmd" / "__init__.py").is_file() else None

def _systemctl(user: bool) -> list[str]:
    # The controller may run without a login session, so the way to the person's own services is named.
    return ["env", f"XDG_RUNTIME_DIR=/run/user/{os.getuid()}", "systemctl", "--user"] if user else ["systemctl"]

async def _service() -> tuple[bool, str] | None:
    """(is it a service of this account, what systemd says about it); None when there is none.

    With one of each kind the running one is meant: it is the one that answers at memory_url.
    """
    loaded = []
    for user in (False, True):
        rc, out = await _run_capture(
            [*_systemctl(user), "show", "taosmd", "-p", "LoadState", "-p", "ActiveState", "-p", "ExecStart", "-p", "WorkingDirectory"], timeout=10.0)
        if rc == 0 and "LoadState=loaded" in out:
            loaded.append((user, out))
    running = [(user, out) for user, out in loaded if re.search(r"^ActiveState=(active|reloading)$", out, re.M)]
    return next(iter(running + loaded), None)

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

def _read_configured_restart(configured_cmd: str) -> list[str] | Skip:
    try:
        restart_argv = shlex.split(configured_cmd)
    except ValueError as exc:
        return Skip(f"taosmd_restart_cmd is not parseable shell syntax: {exc}", notify=True, error=True)
    if not restart_argv:
        return Skip("taosmd_restart_cmd is set but empty; refusing a pull the running service would never load",
                    notify=True, error=True)
    return restart_argv


async def find_local(config) -> Found | Skip:
    memory_url = (getattr(config, "memory_url", "") or "").strip()
    if not _is_local_url(memory_url):
        return Skip("memory_url is not local; the memory service runs on another machine and is updated there.", notify=False)
    configured_dir = (getattr(config, "taosmd_dir", "") or "").strip()
    configured_cmd = (getattr(config, "taosmd_restart_cmd", "") or "").strip()
    if configured_dir:
        folder = Path(configured_dir)
        if not (folder / ".git").exists():
            return Skip(f"taosmd_dir {str(folder)!r} is not a git checkout", notify=True, error=True)
        restart_argv = _read_configured_restart(configured_cmd)
        if isinstance(restart_argv, Skip):
            return restart_argv
        return Found(folder=folder, python=None, restart_argv=restart_argv)
    configured_restart = _read_configured_restart(configured_cmd) if configured_cmd else None
    if isinstance(configured_restart, Skip):
        return configured_restart
    service = await _service()
    if service is None:
        if configured_restart is not None:
            return Skip("taosmd_restart_cmd is set but the memory service folder could not be found (taosmd_dir not configured).",
                        notify=True, error=True)
        return Skip("There is no memory service on this machine. (taosmd_dir not configured)", none_found=True)
    user, out = service
    argv = _parse_execstart(out)
    if not argv or not Path(argv[0]).is_absolute() or not Path(argv[0]).exists():
        return Skip("The memory service folder could not be found.", notify=True)
    folder = _module_folder(argv, out) or await _service_python_dir(argv[0])
    if folder is None or not _valid_source_dir(folder):
        return Skip("The memory service was not installed from its source folder.", notify=True)
    if configured_restart is not None:
        return Found(folder=folder, python=argv[0], restart_argv=configured_restart)
    if not user and not await _sudo_restart_allowed():
        return Skip("The memory service could not be restarted by taOS.", notify=True)
    restart = _systemctl(user) if user else ["sudo", "-n", "systemctl"]
    return Found(folder=folder, python=argv[0], restart_argv=[*restart, "restart", "taosmd"])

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
    # With all it started: a wrapper that lives on after a cancelled update would act after the way back.
    return await _run_capture(argv, cwd=str(cwd), helpers_too=True, timeout=120.0)

async def tell_when_left_out(app) -> None:
    """The owner is told when the memory service stays behind for a reason they can change."""
    found = await find_local(app.state.config)
    if isinstance(found, Skip) and found.notify:
        await _notify(SimpleNamespace(app=app), found.reason)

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
    client, memory_url = getattr(request.app.state, "http_client", None), request.app.state.config.memory_url
    if isinstance(found, Skip):
        if found.none_found and client is not None and (await _health_commit(client, memory_url))[0]:
            found = Skip("A memory service answers on this machine, but taOS does not know how it was started. "
                         "Update it by hand.", notify=True)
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
        reads = await reads_expected(client, memory_url)
        restarted = False
        packages_started = False

        freeze_before: dict[str, str] = {}
        freeze_ok = True
        bad = None   # the new commit, once the folder has left the old one

        async def back() -> tuple[bool, str]:
            return await _go_back(request, folder, old, restart_argv=found.restart_argv, python=found.python,
                                  packages_started=packages_started, restarted=restarted, reads=reads,
                                  freeze_before=freeze_before, freeze_ok=freeze_ok, bad=bad)

        async def give_up(msg: str) -> dict:
            try:
                restored, words = await back()
            except Exception:  # noqa: BLE001
                logger.exception("the way back of the memory update failed")
                restored, words = False, "The old version could not be put back."
            if restarted:
                words += " Its saved data was not changed back."
            await _notify(request, f"{msg} {words}")
            return {"error": f"{msg} {words}", "restored": restored, "commit": old}

        try:
            pull = ["git", "pull", "--ff-only"]
            if commit:
                pull = ["git", "merge", "--ff-only", commit]
            rc, out = await _run_capture(pull, cwd=str(folder), helpers_too=True, timeout=300.0)
            if rc != 0:
                failed = f"taOSmd git pull failed: {out.strip()[-1500:]}"
                new_rc, new_out = await git.run(folder, "rev-parse", "HEAD")
                new_head = new_out.strip()
                if new_rc == 0 and git.COMMIT.match(new_head) and new_head != old:
                    bad = new_head
                return await give_up(failed)
            pulled = out.strip()[-1500:]
            new_rc, new_out = await git.run(folder, "rev-parse", "HEAD")
            new = new_out.strip()
            if new_rc != 0 or not git.COMMIT.match(new):
                raise RuntimeError("the new version cannot be read")
            if new != old:
                bad = new
            if new == old:
                if client is None:
                    msg = "the memory service could not be asked"
                    await _notify(request, msg)
                    return {"error": msg}
                ok, running, _ = await _health_commit(client, memory_url)
                # A healthy service that does not say its version is left alone, or every press would restart it.
                if ok and (running is None or _commits_equal(running, new)):
                    await _clear_notice(request)
                    return {"updated": False, "current": True, "commit": new, "restarted": False}
            if found.python:
                _, before = await _run_capture([found.python, "-m", "pip", "check"], cwd=str(folder), timeout=120.0)
                rc, frozen = await _run_capture([found.python, "-m", "pip", "freeze"], cwd=str(folder), timeout=120.0)
                if rc == 0:
                    freeze_before = _freeze_lines(frozen)
                else:
                    freeze_ok = False
                packages_started = True   # from here on a failure may leave a mix of old and new packages
                rc, out = await _run_capture([found.python, "-m", "pip", "install", "-q", "--no-cache-dir", "-e", f"{folder}[onnx,registry]"], cwd=str(folder), helpers_too=True, timeout=_PIP_TIMEOUT)
                if rc != 0:
                    return await give_up(f"The memory service packages could not be installed: {out.strip()[-800:]}")
                rc, out = await _run_capture([found.python, "-m", "pip", "check"], cwd=str(folder), timeout=120.0)
                wrong = [line for line in out.splitlines() if line.strip() and line not in before.splitlines()]
                if rc != 0 and (wrong or not out.strip()):   # what did not match before the update is not its fault
                    return await give_up(f"The memory service packages do not match: {chr(10).join(wrong)[-800:]}")
            announced = await _announce_restart()
            restarted = True   # before the command: cut off in the middle, the service may be down or new
            rc, out = await _restart(found.restart_argv, folder)
            if rc != 0:
                return await give_up(f"taOSmd restart command failed (rc {rc}): {out.strip()[-1500:]}")
            reason = await _verify_running(request, new, reads)
            if reason is not None:
                return await give_up(f"taOSmd update verification FAILED: {reason}")
            await _clear_notice(request)
            return {"updated": True, "commit": new, "restarted": True, "announced": announced, "output": pulled,
                    **({} if found.python else {"note": "Its packages were not updated, because taosmd_dir is set by hand."})}
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await back()
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("memory update failed")
            return await give_up(f"The memory service could not be updated: {exc}")
