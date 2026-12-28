"""Wait out a GPU-broker hold instead of failing the chat.

While the GPU broker holds an engine (strata-ctl unloaded it for an image job)
that engine's gateway answers 503 with ``error.code == "engine_held"`` and a
``Retry-After``. That is not a failure: the engine comes back in about a
minute. A chat request for it waits here, re-checking at most every
``RECHECK_S`` seconds, and gives up only when ``MAX_WAIT_S`` (the request
timeout) is spent, with the same 503 and the last ``Retry-After``.
"""
from __future__ import annotations

import asyncio
import time
from typing import AsyncGenerator, Awaitable, Callable

import httpx

from tinyagentos.llm_gateway.errors import GatewayError

CODE = "engine_held"
RECHECK_S = 10.0
MIN_WAIT_S = 1.0
MAX_WAIT_S = 120.0  # the gateway's own request timeout (forward.TIMEOUT read)


def _monotonic() -> float:
    return time.monotonic()


async def _sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


def engine_held_error(resp: httpx.Response) -> GatewayError | None:
    """The held error for a 503 ``engine_held`` answer, else None."""
    if resp.status_code != 503:
        return None
    try:
        code = resp.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return None
    if code != CODE:
        return None
    raw = resp.headers.get("Retry-After", "")
    try:
        after = max(0.0, float(raw))
    except ValueError:
        after = RECHECK_S
    return GatewayError(503, "the engine is held for a GPU job and will be back shortly", type="api_error",
                        code=CODE, headers={"retry-after": str(int(after))})


def _delay(exc: GatewayError) -> float:
    try:
        after = float((exc.headers or {}).get("retry-after", RECHECK_S))
    except ValueError:
        after = RECHECK_S
    return min(max(after, MIN_WAIT_S), RECHECK_S)


def _must_wait(exc: GatewayError, start: float, max_wait_s: float) -> float | None:
    """Seconds to sleep before the next attempt, or None when this error is final."""
    if exc.code != CODE:
        return None
    delay = _delay(exc)
    return delay if _monotonic() - start + delay <= max_wait_s else None


async def call_when_released(call: Callable[[], Awaitable], *, max_wait_s: float = MAX_WAIT_S):
    start = _monotonic()
    while True:
        try:
            return await call()
        except GatewayError as exc:
            delay = _must_wait(exc, start, max_wait_s)
            if delay is None:
                raise
        await _sleep(delay)


async def stream_when_released(make_gen: Callable[[], AsyncGenerator[bytes, None]], *,
                               max_wait_s: float = MAX_WAIT_S) -> AsyncGenerator[bytes, None]:
    """Like ``call_when_released`` for a stream: only a hold seen before the first chunk is waited out."""
    start = _monotonic()
    while True:
        gen = make_gen()
        try:
            try:
                first = await gen.__anext__()
            except StopAsyncIteration:
                return
            except GatewayError as exc:
                delay = _must_wait(exc, start, max_wait_s)
                if delay is None:
                    raise
                first = None
            if first is not None:
                yield first
                async for chunk in gen:
                    yield chunk
                return
        finally:
            await gen.aclose()
        await _sleep(delay)
