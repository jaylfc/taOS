from __future__ import annotations

import asyncio
import time

import httpx

from tinyagentos.cluster_update import git
from tinyagentos.run_command import run_capture as _run_capture

REQUIRED_TAOSMD_CAPABILITIES = frozenset({"a2a.v1", "collections.v1", "search.v1"})
_VERIFY_RETRIES = 30
_VERIFY_DELAY = 2.0
_VERIFY_TIMEOUT = 60.0
_READ_TIMEOUT = 300.0
_PIP_TIMEOUT = 900.0


def _commits_equal(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    a, b = a.strip(), b.strip()
    return a == b or a.startswith(b) or b.startswith(a)


def _verify_timing() -> tuple[float, float]:
    delay = _VERIFY_DELAY
    timeout = _VERIFY_TIMEOUT
    retries = _VERIFY_RETRIES
    try:
        delay = float(delay)
        timeout = float(timeout)
        if retries is not None:
            timeout = min(timeout, max(0.0, float(retries) * delay))
    except (TypeError, ValueError):
        pass
    return delay, timeout


async def _health_commit(client, memory_url: str) -> tuple[bool, str | None, str | None]:
    try:
        resp = await client.get(f"{memory_url}/health", timeout=httpx.Timeout(5.0, connect=3.0))
    except Exception as exc:  # noqa: BLE001
        return False, None, str(exc)
    if resp is None:
        return False, None, "the memory service could not be asked"
    if resp.status_code != 200:
        return False, None, f"HTTP {resp.status_code}"
    if not resp.headers.get("content-type", "").startswith("application/json"):
        return False, None, "non-JSON health response"
    try:
        body = resp.json()
    except ValueError:
        return False, None, "invalid JSON health response"
    caps = body.get("capabilities") if isinstance(body, dict) else None
    if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
        return False, None, "missing capabilities list" if not isinstance(caps, list) else "non-string capabilities"
    missing = REQUIRED_TAOSMD_CAPABILITIES - set(caps)
    if missing:
        return False, None, f"missing capability identifiers: {sorted(missing)}"
    commit = body.get("commit") if isinstance(body, dict) else None
    return True, commit if isinstance(commit, str) else None, None


async def _read_status(client, memory_url: str) -> int | None:
    """The status of one message read; None when nothing answers. This read opens the data, /health does not."""
    try:
        resp = await client.get(f"{memory_url}/a2a/messages?limit=1", timeout=httpx.Timeout(5.0, connect=3.0))
        return resp.status_code
    except Exception:  # noqa: BLE001
        return None


async def reads_expected(client, memory_url: str) -> tuple[int, ...]:
    """What a message read may answer after an update, asked before it.

    taOS holds no token for the memory service. One that asks for a token says 401 or 403 before and
    after; one that was open must be open again. Nothing to compare with: each of them is an answer.
    """
    before = await _read_status(client, memory_url) if client is not None else None
    if before is None:
        return (200, 401, 403)
    return (200, before) if before in (401, 403) else (200,)


async def _verify_running(request, expected_commit: str, reads: tuple[int, ...] = (200,)) -> str | None:
    """None when *expected_commit* runs and reads its data, else what is wrong.

    The right version must report within _VERIFY_TIMEOUT. The first read may take longer (the word index
    is built again, that grows with the messages): up to _READ_TIMEOUT while the service keeps reporting.
    """
    memory_url = request.app.state.config.memory_url
    client = getattr(request.app.state, "http_client", None)
    if client is None:
        return "the memory service could not be asked"
    delay, timeout = _verify_timing()
    up_by = time.monotonic() + timeout
    read_by = None
    while True:
        ok, commit, reason = await _health_commit(client, memory_url)
        if ok and commit is not None and not _commits_equal(commit, expected_commit):
            ok, reason = False, f"health reported a different commit ({commit[:12]})"
        limit = up_by
        if ok:
            status = await _read_status(client, memory_url)
            if status in reads:
                return None
            reason = f"reading messages did not work ({'no answer' if status is None else f'HTTP {status}'})"
            if status is None or status >= 500:
                read_by = limit = read_by or time.monotonic() + _READ_TIMEOUT
        if time.monotonic() >= limit:
            return reason or "health check failed"
        await asyncio.sleep(delay)


async def verify_taosmd_running(request) -> str | None:
    memory_url = request.app.state.config.memory_url
    client = getattr(request.app.state, "http_client", None)
    if client is None:
        return "the memory service could not be asked"
    try:
        resp = await client.get(f"{memory_url}/health", timeout=httpx.Timeout(5.0, connect=3.0))
    except Exception as exc:  # noqa: BLE001
        return f"taOSmd /health unreachable at {memory_url}: {exc}"
    if resp is None:
        return "the memory service could not be asked"
    if resp.status_code != 200:
        return f"taOSmd /health returned HTTP {resp.status_code} (expected 200)"
    ct = resp.headers.get("content-type", "")
    if not ct.startswith("application/json"):
        return f"taOSmd /health Content-Type is {ct or 'missing'!r}, not application/json — a text/html 200 means the SPA catch-all answered, not the memory service"
    try:
        body = resp.json()
    except ValueError:
        return "taOSmd /health claimed application/json but the body does not parse"
    caps = body.get("capabilities") if isinstance(body, dict) else None
    if not isinstance(caps, list):
        return "taOSmd /health body has no capabilities list"
    if not all(isinstance(c, str) for c in caps):
        return "taOSmd /health capabilities list contains non-string entries"
    missing = REQUIRED_TAOSMD_CAPABILITIES - set(caps)
    return f"taOSmd /health is missing capability identifiers: {sorted(missing)}" if missing else None


async def _go_back(request, folder, old: str, *, restart_argv, python=None, packages_started=False,
                   restarted=False, reads=(200,)) -> tuple[bool, str]:
    """Put *old* back: folder, packages, service. True only when all that was touched is really back."""
    rc, _ = await git.run(folder, "reset", "--keep", old)
    put_back = rc == 0
    if packages_started and python:
        rc, _ = await _run_capture(
            [python, "-m", "pip", "install", "-q", "--no-cache-dir", "-e", f"{folder}[onnx,registry]"],
            cwd=str(folder), timeout=_PIP_TIMEOUT,
        )
        put_back = put_back and rc == 0
    if not restarted:
        return put_back, ("The old version still runs." if put_back else
                          "The old version still runs, but its files or packages could not be put back.")
    await _run_capture(list(restart_argv), cwd=str(folder), timeout=120.0)
    reason = await _verify_running(request, old, reads)
    if reason is not None:
        return False, f"The old version does not run again: {reason}"
    return put_back, ("The old version runs again." if put_back else
                      "The service runs, but its files or packages could not be put back.")
