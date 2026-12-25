"""Inbox link routes for the A2A bus proxy (tsk-fxom6t).

claim, heartbeat, inbox stream, state and ack, proxied to the taOSmd
coordination bus under /api/a2a/bus. The agent is ONLY the caller's verified
registry token ``sub``: it is checked here and then forwarded verbatim, never
taken from a body or query field. A signed-in person or the host local token
gets 403 on every one of these routes. taOSmd's status and JSON body come back
unchanged (409 above all); a 404 from an older bus and a 401 from a bus with a
shared service token are said plainly and never retried.

These routes live in their own module so ``routes/a2a_bus.py`` stays inside its
file-size baseline; ``a2a_bus.py`` folds this router into its own with
``include_router`` so they mount wherever the bus proxy mounts. No message text
and no token ever reaches a log line.
"""
from __future__ import annotations

import asyncio
import logging

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from tinyagentos.text_repair import clean_json

from tinyagentos.a2a_bus_access import (
    _bearer_token,
    _bus_read_headers,
    _bus_url,
)
from tinyagentos.agent_token_auth import check_agent_scope

logger = logging.getLogger(__name__)

router = APIRouter()

# How long an open inbox stream waits between re-checks that the caller still
# holds the right to read. A right taken away ends the stream at the next check.
_RIGHT_CHECK_SECONDS = 15.0
# How often the relay looks for the client going away. 1 s, not 0.05 s: the
# server also cancels the response itself when the client leaves, so a fast
# poll is 20 wake-ups a second per agent for nothing.
_DISCONNECT_POLL_SECONDS = 1.0
# Upstream timeout for the five POST link routes (never the stream).
_POST_TIMEOUT_SECONDS = 10.0
# The stream upstream gets a CONNECT limit and a READ limit, never timeout=None:
# a dead connection must end, not hang. taOSmd writes a keepalive every 5 s when
# quiet, so a 30 s read timeout still sees it. A read timeout ends the stream
# like a fault.
_STREAM_CONNECT_SECONDS = 10.0
_STREAM_READ_SECONDS = 30.0
_STREAM_TIMEOUT = httpx.Timeout(_STREAM_READ_SECONDS, connect=_STREAM_CONNECT_SECONDS)

# Body allow lists. The agent is the token's sub, so no identity field is ever
# accepted; an unknown field is a 400, not a silent pass-through.
_CLAIM_FIELDS = frozenset({"placement", "takeover", "start_after", "allow_many"})
_HEARTBEAT_FIELDS = frozenset({"generation", "busy"})
_STATE_FIELDS = frozenset({"generation", "attempt", "state", "error"})
_ACK_FIELDS = frozenset({"message_id"})


async def _agent_identity(request: Request) -> str:
    """Return the caller's agent canonical_id, or raise.

    A signed-in person (admin or not) or the host local token is never an agent
    inbox: 403. No Bearer at all: 401, and the
    caller never reaches taOSmd. A Bearer that verifies but is a human-principal
    token (check_agent_scope returns None): 403. A bad token or a missing /
    revoked grant raises 401 / 403 from check_agent_scope and propagates.
    """
    # session_validated, never user_id: an agent's own token carries its owner there
    if getattr(request.state, "is_admin", False) or getattr(request.state, "session_validated", False):
        raise HTTPException(
            status_code=403,
            detail="inbox link routes need the agent's own registry token",
        )
    auth = request.headers.get("Authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing Bearer token")
    cid = await check_agent_scope(request, "a2a_receive")
    if cid is None:
        # A Bearer is present but it is not an agent (a human-principal token).
        raise HTTPException(
            status_code=403,
            detail="inbox link routes need the agent's own registry token",
        )
    return cid


def _upstream_headers(request: Request) -> dict[str, str]:
    """The caller's OWN registry JWT for the upstream call, crossing rule applied.

    Returns {} when the credential may not cross (a non-loopback http bus); the
    request then goes on without one, exactly as the read proxies do.
    """
    return _bus_read_headers(_bearer_token(request))


async def _forward_json(
    request: Request, bus_path: str, allowed: frozenset[str], cid: str
):
    """One POST to taOSmd; its status and JSON body come back unchanged.

    The body is filtered to *allowed* (unknown fields are a 400). Exactly one
    upstream call is made: a 404 from an older bus, a 401 from a shared service
    token and a 409 are all returned as they are, never retried. *cid* is the
    caller's identity: after the body is read and checked, and right before the
    upstream call, the right is re-checked, so a grant taken away while the body
    was still on its way does not go through.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body must be a JSON object")
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise HTTPException(
            status_code=400, detail=f"unknown field(s): {', '.join(unknown)}"
        )
    payload = {key: body[key] for key in allowed if key in body}
    if not await _right_still_holds(request, cid):
        raise HTTPException(
            status_code=403, detail="the right to read this inbox was taken away"
        )
    bus = _bus_url()
    headers = _upstream_headers(request)
    try:
        async with httpx.AsyncClient(
            timeout=_POST_TIMEOUT_SECONDS, follow_redirects=False
        ) as client:
            resp = await client.post(
                f"{bus}{bus_path}", json=payload, headers=headers or None
            )
    except Exception as exc:  # noqa: BLE001 (outage, not a client error)
        logger.warning("a2a inbox %s unreachable (%s): %s", bus_path, bus, type(exc).__name__)
        raise HTTPException(status_code=502, detail="a2a bus unavailable")
    try:
        data = resp.json()
        data = clean_json(data)
    except Exception:
        data = {"error": resp.text[:200]}
    return JSONResponse(data, status_code=resp.status_code)


@router.post("/api/a2a/bus/link/claim")
async def link_claim(request: Request):
    cid = await _agent_identity(request)
    return await _forward_json(request, "/a2a/link/claim", _CLAIM_FIELDS, cid)


@router.post("/api/a2a/bus/link/heartbeat")
async def link_heartbeat(request: Request):
    cid = await _agent_identity(request)
    return await _forward_json(request, "/a2a/link/heartbeat", _HEARTBEAT_FIELDS, cid)


@router.post("/api/a2a/bus/inbox/{message_id}/state")
async def inbox_state(request: Request, message_id: str):
    cid = await _agent_identity(request)
    # 1 to 18 ASCII digits, anything else the same 404 taOSmd gives for a missing
    # row, so the answer never says whether the message exists.
    if not (1 <= len(message_id) <= 18 and message_id.isascii() and message_id.isdigit()):
        return JSONResponse({"error": "no_row"}, status_code=404)
    return await _forward_json(request, f"/a2a/inbox/{message_id}/state", _STATE_FIELDS, cid)


@router.post("/api/a2a/bus/ack")
async def bus_ack(request: Request):
    cid = await _agent_identity(request)
    return await _forward_json(request, "/a2a/ack", _ACK_FIELDS, cid)


async def _right_still_holds(request: Request, cid: str) -> bool:
    """True while *cid* is still active and still holds an active grant.

    Re-runs the same check as the gate, so a revoked grant, a suspended agent or
    an expired token all read as False and end the open stream. Fail closed.
    """
    try:
        return (await check_agent_scope(request, "a2a_receive")) == cid
    except HTTPException:
        return False
    except Exception:
        return False


async def _wait_disconnect(request: Request, ended: asyncio.Event) -> None:
    """Return as soon as the client goes away or *ended* is set.

    Stopped with the event and never with cancel(): is_disconnected() runs in a
    cancel scope of its own, which swallows a cancel that lands in it. The poll
    would then go on until the client leaves, and the client waits for the end
    of the stream: neither would ever end.
    """
    while not ended.is_set():
        try:
            if await request.is_disconnected():
                return
        except Exception:  # noqa: BLE001 (cannot be asked any more: gone)
            return
        try:
            await asyncio.wait_for(ended.wait(), _DISCONNECT_POLL_SECONDS)
        except asyncio.TimeoutError:
            pass


async def _close_quietly(upstream: httpx.Response, client: httpx.AsyncClient) -> None:
    """Close both; a fault while closing the first never skips the second."""
    try:
        await upstream.aclose()
    except Exception as exc:  # noqa: BLE001 (the connection is given up anyway)
        logger.debug("a2a inbox stream close: %s", type(exc).__name__)
    finally:
        await client.aclose()


@router.get("/api/a2a/bus/inbox/stream")
async def inbox_stream(request: Request):
    """SSE relay of ONE agent's own mail from taOSmd /a2a/inbox/stream.

    The generation comes from the query; the agent is the token. Frames are
    relayed as they arrive with no waiting between them. The stream ends when
    the client goes away, when the right to read is taken away (re-checked every
    _RIGHT_CHECK_SECONDS), or when taOSmd ends it. Last-Event-ID is forwarded
    unchanged; taOSmd ignores it (the delivery rows are the position).
    """
    cid = await _agent_identity(request)
    unknown = sorted(set(request.query_params.keys()) - {"generation"})
    if unknown:
        raise HTTPException(
            status_code=400, detail=f"unknown query parameter(s): {', '.join(unknown)}"
        )
    generation = request.query_params.get("generation")
    # Same rule as for the message id: 1 to 18 ASCII digits. isdigit() would
    # take non-ASCII digits (e.g. Arabic-Indic) and any length.
    if generation is None or not (
        1 <= len(generation) <= 18 and generation.isascii() and generation.isdigit()
    ):
        raise HTTPException(status_code=400, detail="'generation' is required")

    bus = _bus_url()
    params = {"generation": generation}
    headers = _upstream_headers(request)
    last_event_id = request.headers.get("Last-Event-ID") or request.headers.get(
        "last-event-id"
    )
    if last_event_id:
        headers["Last-Event-ID"] = last_event_id

    # OPEN the upstream BEFORE returning the StreamingResponse, so taOSmd's
    # status is looked at: it refuses BEFORE it opens the stream (401, 403, 400,
    # 404 on an older bus, 409 old_generation) with a JSON body, and that must
    # come back with its status and body, not as a 200 text/event-stream with
    # the JSON as a "frame".
    client = httpx.AsyncClient(timeout=_STREAM_TIMEOUT, follow_redirects=False)
    req = client.build_request(
        "GET", f"{bus}/a2a/inbox/stream", params=params, headers=headers
    )
    try:
        upstream = await client.send(req, stream=True)
    except asyncio.CancelledError:
        await client.aclose()
        raise
    except Exception:  # noqa: BLE001 (bus not reachable at the opening)
        await client.aclose()
        logger.warning("a2a inbox stream open failed for an agent (%s)", bus)
        return JSONResponse({"error": "a2a bus unavailable"}, status_code=502)

    if upstream.status_code != 200:
        # Not a stream: read the body, close BOTH, and return the same status
        # and JSON body as _forward_json does.
        # A streamed response has no body until aread().
        try:
            await upstream.aread()
            try:
                body = upstream.json()
                body = clean_json(body)
            except ValueError:
                body = {"error": upstream.text[:200]}
        except httpx.HTTPError:
            body = {"error": "a2a bus unavailable"}
        finally:
            await _close_quietly(upstream, client)
        return JSONResponse(body, status_code=upstream.status_code)

    async def relay():
        frame: list[str] = []
        ended = asyncio.Event()
        try:
            it = upstream.aiter_lines().__aiter__()
            next_line = asyncio.ensure_future(it.__anext__())
            disconnect = asyncio.ensure_future(_wait_disconnect(request, ended))
            right = asyncio.ensure_future(asyncio.sleep(_RIGHT_CHECK_SECONDS))
            try:
                while True:
                    done, _pending = await asyncio.wait(
                        {next_line, disconnect, right},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if disconnect in done:
                        break
                    if right in done:
                        if not await _right_still_holds(request, cid):
                            break
                        right = asyncio.ensure_future(
                            asyncio.sleep(_RIGHT_CHECK_SECONDS)
                        )
                    if next_line in done:
                        try:
                            line = next_line.result()
                        except StopAsyncIteration:
                            # A clean end: an UNFINISHED frame is dropped, never
                            # sent as a whole one (a cut data line would be read
                            # as a mail). Only a complete frame goes out.
                            break
                        except Exception:
                            # One pass raised (incl. a read timeout on a dead
                            # connection): end the stream, but say so, so the
                            # client can tell a fault from a clean end. The
                            # unfinished frame is dropped, not sent.
                            yield ": stream error\n\n"
                            break
                        if line == "":
                            if frame:
                                yield "\n".join(frame) + "\n\n"
                                frame = []
                        else:
                            frame.append(line)
                        next_line = asyncio.ensure_future(it.__anext__())
            finally:
                # Wait for the tasks: closing the upstream while a read is
                # still running in it is an error.
                ended.set()
                right.cancel()
                next_line.cancel()
                await asyncio.gather(disconnect, right, next_line, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            # The 200 is already out: log the fault WITHOUT the body or the
            # token, then end the stream quietly.
            logger.warning("a2a inbox stream relay ended for an agent (%s)", bus)
            yield ": stream error\n\n"
        finally:
            # Close upstream and client in EVERY way out, also after a fault.
            await _close_quietly(upstream, client)

    return StreamingResponse(
        relay(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
