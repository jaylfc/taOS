"""Which commit a plan aims at, and which of two commits is the newer one.

The answers come from the controller's own checkout. Installs are shallow
clones, so an older commit may be missing at first; it is fetched before the
answer is "cannot tell". Cannot tell is never taken as "older".
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import signal
import uuid
import weakref
from pathlib import Path

COMMIT = re.compile(r"^[0-9a-f]{40}$")
SAME, OLDER, NEWER, APART, UNKNOWN = "same", "older", "newer", "apart", "unknown"
COMPAT_FILE = "update-compat.json"
_DEEPEN = "1000"
# Fetches into one checkout take turns. While git fetches, it walks every ref; a
# ref that another fetch makes or removes in that moment ends it with "bad object".
_turns: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[Path, asyncio.Lock]] = weakref.WeakKeyDictionary()


class GitError(Exception):
    """The version could not be read; the text says what happened."""


async def end(proc: asyncio.subprocess.Process) -> None:
    """End a process started in a session of its own, and everything it started.

    git leaves the network to helpers of its own; one that lives on can still
    write into the checkout and keeps the output open. The wait is bounded.
    """
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(asyncio.TimeoutError):
        await asyncio.wait_for(proc.wait(), 5)


async def run(cwd: Path | str, *args: str, timeout: float = 120, env: dict | None = None) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        "git", *args, cwd=str(cwd), start_new_session=True,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env=env)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        await end(proc)
        return -1, f"git {args[0]} did not finish within {timeout:.0f} s"
    except asyncio.CancelledError:
        await end(proc)
        raise
    return proc.returncode or 0, out.decode("utf-8", errors="replace").strip()


def turn(cwd: Path | str) -> asyncio.Lock:
    """The lock of this checkout, one per event loop: a lock cannot be shared between two."""
    here = _turns.setdefault(asyncio.get_running_loop(), {})
    return here.setdefault(Path(cwd).resolve(), asyncio.Lock())


async def fetch(cwd: Path | str, *args: str, timeout: float = 120) -> tuple[int, str]:
    async with turn(cwd):
        return await run(cwd, "fetch", "--quiet", *args, timeout=timeout)


async def fetch_branch(cwd: Path | str, branch: str, timeout: float = 120) -> tuple[int, str]:
    """Fetch *branch* into its remote-tracking ref, whatever the clone's refspec.

    A bare ``git fetch origin <branch>`` only writes ``refs/remotes/origin/
    <branch>`` when ``remote.origin.fetch`` covers it; on a single-branch
    clone it does not, so ``origin/<branch>`` goes stale and every reader of
    that ref (the update check, the update probe, the branch switch) keeps
    seeing the old tip. An explicit refspec works on every clone shape.
    ``LC_ALL=C`` pins the error text so a translated git still reports a
    missing branch as ``couldn't find remote ref`` (tsk-oqv3ue).
    """
    env = {**os.environ, "LC_ALL": "C"}
    refspec = f"+refs/heads/{branch}:refs/remotes/origin/{branch}"
    async with turn(cwd):
        return await run(cwd, "fetch", "--quiet", "origin", refspec,
                         timeout=timeout, env=env)


async def head(cwd: Path) -> str | None:
    try:
        rc, out = await run(cwd, "rev-parse", "HEAD", timeout=20)
    except OSError:
        return None
    return out if rc == 0 and COMMIT.match(out) else None


async def newest(cwd: Path, branch: str) -> str:
    """The commit *branch* has on the remote right now."""
    # A name of its own: FETCH_HEAD belongs to whichever fetch came last, and two
    # fetches at once cannot both move origin/<branch> (so: an empty refmap).
    own = f"refs/taos-update/{uuid.uuid4().hex}"
    async with turn(cwd):
        try:
            rc, out = await run(cwd, "fetch", "--quiet", "--no-write-fetch-head", "--refmap=", "origin", "--",
                                f"+refs/heads/{branch}:{own}")
            if rc != 0:
                raise GitError(f"The newest version could not be fetched: {out[-300:]}")
            rc, out = await run(cwd, "rev-parse", "--verify", own)
            if rc != 0 or not COMMIT.match(out):
                raise GitError("The newest version could not be read after the fetch.")
            return out
        finally:
            await run(cwd, "update-ref", "-d", own)


async def _has(cwd: Path, commit: str) -> bool:
    return (await run(cwd, "cat-file", "-e", f"{commit}^{{commit}}"))[0] == 0


async def _look(cwd: Path, commit: str, target: str) -> str:
    if not (await _has(cwd, commit) and await _has(cwd, target)):
        return UNKNOWN
    for first, second, answer in ((commit, target, OLDER), (target, commit, NEWER)):
        rc, _ = await run(cwd, "merge-base", "--is-ancestor", first, second)
        if rc == 0:
            return answer
        if rc != 1:
            return UNKNOWN
    return APART


async def compare(cwd: Path, commit: str, target: str, branch: str) -> str:
    """How *commit* stands to *target*: same, older, newer, apart or unknown."""
    if commit == target:
        return SAME
    if not (COMMIT.match(commit) and COMMIT.match(target)):
        return UNKNOWN
    answer = await _look(cwd, commit, target)
    if answer in (OLDER, NEWER):
        return answer
    # Not settled yet: the branch may have moved on, or the history is cut short.
    await fetch(cwd, "--refmap=", "origin", "--", branch)
    answer = await _look(cwd, commit, target)
    for _ in range(2):
        if answer in (OLDER, NEWER) or (await run(cwd, "rev-parse", "--is-shallow-repository"))[1] != "true":
            return answer
        rc, _ = await fetch(cwd, "--refmap=", f"--deepen={_DEEPEN}", "origin", "--", branch, timeout=600)
        if rc != 0:
            return UNKNOWN
        answer = await _look(cwd, commit, target)
    if answer == APART and (await run(cwd, "rev-parse", "--is-shallow-repository"))[1] == "true":
        return UNKNOWN   # the common start may lie before the cut
    return answer


async def serves_previous_workers(cwd: Path, target: str) -> bool:
    """False only when the release itself says that it cannot (its manifest)."""
    rc, out = await run(cwd, "show", f"{target}:{COMPAT_FILE}")
    if rc != 0:
        return True
    try:
        return json.loads(out).get("serves_previous_workers", True) is not False
    except (ValueError, AttributeError) as exc:
        raise GitError(f"{COMPAT_FILE} of the new version cannot be read: {exc}") from exc
