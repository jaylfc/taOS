"""One home for running a subprocess and capturing its output."""
from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from tinyagentos.cluster_update import git


async def run_capture(
    cmd: list[str],
    *,
    cwd: str | Path | None = None,
    timeout: float | None = 600.0,
    env: dict[str, str] | None = None,
    helpers_too: bool = False,
) -> tuple[int, str]:
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=str(cwd) if cwd is not None else None,
            env=env,
            start_new_session=helpers_too,
        )
    except FileNotFoundError as exc:
        return 127, str(exc)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode or 0, out.decode() if out else ""
    except asyncio.TimeoutError:
        if helpers_too:
            await git.end(proc)
        else:
            with contextlib.suppress(Exception):
                proc.kill()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=2.0)
        return -1, f"[TIMEOUT after {timeout}s] cmd: {' '.join(cmd[:3])}..."
    except asyncio.CancelledError:
        if helpers_too:
            await git.end(proc)
        raise
