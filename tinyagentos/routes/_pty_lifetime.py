"""Keep a terminal PTY from outliving the client that asked for it."""

from __future__ import annotations

import asyncio


async def await_to_completion(coro) -> None:
    """Await a cleanup coroutine to completion even if this task is
    cancelled again while waiting (same pattern as
    routes/agent_auth_requests._await_cleanup): shield alone returns
    control on a second cancellation while the cleanup runs detached.
    Cleanup failures are dropped here; the cleanup steps log their own
    failures and must never mask the handler's outcome."""
    task = asyncio.ensure_future(coro)
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            continue
        except Exception:  # noqa: BLE001 - cleanup is best-effort
            break
    if task.done() and not task.cancelled():
        task.exception()


async def spawn_or_close(spawn_pty, *args):
    """Run the blocking ``spawn_pty(*args)`` in a worker thread, return its handle.

    The thread cannot be cancelled. If the client disconnects while it runs,
    the caller is cancelled but the thread still creates the PTY, so without
    this nobody would ever close it. On cancellation, wait for the handle
    (also through further cancellations), close it, then re-raise.
    """
    spawn = asyncio.ensure_future(asyncio.to_thread(spawn_pty, *args))
    try:
        return await asyncio.shield(spawn)
    except asyncio.CancelledError:
        while not spawn.done():
            try:
                await asyncio.shield(spawn)
            except asyncio.CancelledError:
                continue
            except Exception:  # noqa: BLE001 - the spawn failed; nothing was created
                break
        if not spawn.cancelled() and spawn.exception() is None:
            await await_to_completion(asyncio.to_thread(spawn.result().close))
        raise
