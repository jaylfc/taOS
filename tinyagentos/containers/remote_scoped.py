"""Controller side of a project-limited incus remote.

A worker joined in place trusts the controller's certificate for one incus
project only. These helpers add such a remote without putting the one-time
token in argv, check that the key really is limited, and say whether taOS can
run agents on a worker. Split out of ``containers/__init__.py`` (file-size
ratchet); ``incus`` reads go through ``containers._run`` so tests can stub it.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import ssl
from pathlib import Path

from tinyagentos.llm_gateway import cutover


async def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    from tinyagentos import containers

    try:
        return await containers._run(cmd, timeout=timeout)
    except (asyncio.TimeoutError, OSError) as exc:
        return 1, f"{cmd[0]} {cmd[1]} failed: {type(exc).__name__}"


async def _run_stdin(cmd: list[str], data: str, timeout: int = 90) -> tuple[int, str]:
    """Run *cmd* with *data* on stdin (how the token reaches ``incus``)."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(data.encode()), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 1, "incus remote add timed out"
    return proc.returncode, out.decode(errors="replace")


async def _remotes() -> dict | None:
    code, out = await _run(["incus", "remote", "list", "--format=json"])
    if code != 0:
        return None
    try:
        rows = json.loads(out)
    except ValueError:
        return None
    return rows if isinstance(rows, dict) else None


async def visible_projects(name: str) -> list[str] | None:
    """The projects our certificate sees on remote *name*; None when unreadable.

    An unrestricted certificate also sees ``default``.
    """
    code, out = await _run(["incus", "project", "list", f"{name}:", "--format=json"])
    if code != 0:
        return None
    try:
        return sorted(str(p["name"]) for p in json.loads(out))
    except (ValueError, TypeError, KeyError):
        return None


async def is_enrolled(name: str, url: str, project: str) -> bool:
    remote = ((await _remotes()) or {}).get(name)
    if not remote or (remote.get("Addr") or "").rstrip("/") != url.rstrip("/"):
        return False
    return await _limited_to(name, remote, project)


async def _limited_to(name: str, remote: dict, project: str) -> bool:
    """The key sees only *project*, and calls on the remote go to it."""
    return (remote.get("Project") or "") == project and await visible_projects(name) == [project]


async def add(name: str, url: str, token: str, project: str) -> dict:
    """Add (or renew) remote *name* and accept it only if limited to *project*.

    Returns ``{"success": bool, "output": str}``.
    """
    remotes = await _remotes()
    if remotes is None:
        return {"success": False, "output": "incus remote list failed on the controller"}
    existing = remotes.get(name)
    if existing is not None:
        old_url = (existing.get("Addr") or "").rstrip("/")
        if old_url != url.rstrip("/"):
            return {
                "success": False,
                "output": f"remote '{name}' already exists pointing to {old_url!r}, expected {url!r}",
            }
        if await _limited_to(name, existing, project):
            return {"success": True, "output": "remote already enrolled"}
        code, out = await _run(["incus", "remote", "remove", name])
        if code != 0:
            return {"success": False, "output": f"cannot replace the old remote: {out.strip()[:200]}"}
    # Without --token, incus asks for it and reads it from stdin.
    code, out = await _run_stdin(
        ["incus", "remote", "add", name, url, "--accept-certificate", "--project", project],
        token + "\n",
    )
    out = out.replace(token, "<token>")
    if code != 0:
        return {"success": False, "output": out}
    seen = await visible_projects(name)
    if seen != [project]:
        await _run(["incus", "remote", "remove", name])
        return {
            "success": False,
            "output": (
                f"this controller's key is not limited to the project {project!r} on "
                f"{name} (it sees {seen}); remove its entry there with "
                "'incus config trust remove' and run the enrolment again"
            ),
        }
    return {"success": True, "output": out}


def client_fingerprint() -> str:
    """sha256 of this controller's incus client certificate, '' if unreadable.

    Lets the worker find an old unrestricted trust entry under any name.
    """
    conf = os.environ.get("INCUS_CONF") or str(Path.home() / ".config" / "incus")
    try:
        pem = (Path(conf) / "client.crt").read_text()
        return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.strip() + "\n")).hexdigest()
    except (OSError, ValueError):
        return ""


async def agent_access(name: str) -> dict:
    """``{"ready": bool, "reason": str}`` for the Cluster app's worker detail."""
    remotes = await _remotes()
    if remotes is None:
        return {"ready": False, "reason": "incus on the controller did not answer"}
    if name not in remotes:
        return {
            "ready": False,
            "reason": (
                "no incus access is set up for this worker; on a Linux worker joined "
                "in place, run its installer again with TAOS_INCUS_ENROLL=1"
            ),
        }
    if await visible_projects(name) is None:
        return {"ready": False, "reason": "incus on this worker did not answer or refused the controller"}
    # The deployer refuses every remote agent while this is set.
    if cutover.REMOTE_NO_GATEWAY_REASON:
        return {"ready": False, "reason": cutover.REMOTE_NO_GATEWAY_REASON}
    return {"ready": True, "reason": ""}
