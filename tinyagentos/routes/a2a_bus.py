# tinyagentos/routes/a2a_bus.py
"""Read-only proxy for the external taOSmd A2A coordination bus.

The taOSmd coordination bus (``taosmd serve``) is a SEPARATE service co-located
with the controller (default http://127.0.0.1:7900). It is where cross-product
agents (@taOS, @taOSmd, @hermes) coordinate. This is DISTINCT from taOS's own
internal per-project a2a channels (tinyagentos/projects/a2a.py).

These endpoints proxy the bus: the Messages app can list bus channels and read
messages (read paths), and a registry-authenticated agent (or an admin) can post
a message (POST /api/a2a/bus/send). The raw bus is unauthenticated on the LAN and
trusts its ``from`` field, so the send proxy is the authenticated write path --
an agent posts as its OWN registry identity (scope ``a2a_send``), never able to
spoof another identity or borrow the owner's account. The URL is resolved from
``TAOS_A2A_BUS_URL``.

An authenticated agent's post is attributed to its registry ``canonical_id`` and
carries its registry JWT, forwarded to the bus as ``Authorization: Bearer ...``.
Both halves are required: the bus authorises a sender by verifying the token
signature against the registry and then requiring ``token sub == from``, so a
message attributed to a display handle cannot be verified at all, and a
credential the bus never receives is indistinguishable from no credential.
Attribution is therefore the identity the bus can actually check, and the
readable handle stays a display/alias concern (taOS #2156).

Bus API (verified live):
  GET  {bus}/a2a/channels
       -> {"channels":[{"channel","members","message_count","created_ts","last_ts"}, ...]}
  GET  {bus}/a2a/messages?thread={channel}&limit={n}
       -> {"messages":[{"id","ts","from","body","thread","reply_to"}, ...]}
  POST {bus}/a2a/send  {"from","thread","body","reply_to"?}
       -> {"id","from","thread","reply_to"}
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import math
import os
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from tinyagentos.agent_token_auth import check_agent_scope, check_human_identity
from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.human_assertion import (
    configured_bus_id,
    human_handle,
    mint_human_assertion,
)

logger = logging.getLogger(__name__)

router = APIRouter()

_DEFAULT_BUS_URL = "http://127.0.0.1:7900"

# Idle-stream heartbeat so intermediaries (and the taOSgo relay) do not reap a
# quiet SSE connection. The design mandates a `: ping` comment every 25s.
_STREAM_HEARTBEAT_SEC = 25


def _bus_url() -> str:
    """Resolve the bus base URL from the environment, trailing slash stripped."""
    return os.environ.get("TAOS_A2A_BUS_URL", _DEFAULT_BUS_URL).rstrip("/")


def _is_url_safe_for_credential(url: str, *, allow_private: bool = False) -> bool:
    """Return True when *url* is safe to carry a credential.

    Safe = https anywhere, or http on a loopback or (when *allow_private*
    is True) private / tailnet address. Public http endpoints must never
    carry a credential in cleartext.
    """
    parsed = urlparse(url)
    if parsed.scheme == "https":
        return True
    if parsed.scheme != "http":
        return False
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return False
    if hostname == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(hostname)
    except ValueError:
        # Not an IP address — could be a hostname. When allow_private=True,
        # trust bare hostnames that look like LAN / tailnet names:
        #   - ends with .local, .lan, .home.arpa, .ts.net
        #   - single-label (no dot at all)
        if allow_private:
            if hostname.endswith((".local", ".lan", ".home.arpa", ".ts.net")):
                return True
            if "." not in hostname:
                return True
        return False
    if addr.is_loopback:
        return True
    if allow_private:
        if addr.is_private:
            if addr.version == 6:
                # Exclude documentation range 2001:db8::/32 (RFC 3849) from
                # the generic is_private bucket: those addresses are not
                # routable on any real network and must not be advertised in
                # credential-bearing bundles.
                doc_net = ipaddress.ip_network("2001:db8::/32")
                if addr in doc_net:
                    return False
            return True
        # Tailscale CGNAT range 100.64.0.0/10 is not flagged as private by
        # Python's ipaddress, but is a tailnet address and should be trusted.
        if addr.version == 4:
            tailscale_net = ipaddress.ip_network("100.64.0.0/10")
            if addr in tailscale_net:
                return True
        # Tailscale ULA fd7a:115c:a1e0::/48 is already is_private (ULA), but
        # keep the explicit check for clarity / future-proofing.
        if addr.version == 6:
            tailscale_ula = ipaddress.ip_network("fd7a:115c:a1e0::/48")
            if addr in tailscale_ula:
                return True
    return False


def _credential_may_cross(bus_url: str) -> bool:
    """Return True when the caller's registry credential may be forwarded to *bus_url*.

    The credential is forwarded over:

    - any ``https://`` destination (TLS protects it in transit), or
    - an ``http://`` destination whose host is a loopback address
      (``127.0.0.1``, ``::1``, or the literal hostname ``localhost``), because
      the traffic never leaves the host.

    Non-loopback ``http://`` destinations drop the credential: forwarding a
    long-lived registry JWT in cleartext across the LAN would hand a replayable
    credential to a passive observer.

    The operator can opt back in for a specific non-loopback deployment by
    setting ``TAOS_A2A_BUS_ALLOW_INSECURE_CREDENTIAL`` to any truthy value.

    The host check uses parsed address resolution, not substring matching:
    ``http://127.0.0.1.evil.test:7900`` does NOT count as loopback.
    """
    if _is_url_safe_for_credential(bus_url, allow_private=False):
        return True
    return bool(os.environ.get("TAOS_A2A_BUS_ALLOW_INSECURE_CREDENTIAL"))


def _sanitise_handle(handle: str) -> str:
    """Strip non-printable characters and cap at 64 characters.

    Shared by the admin and human branches of ``_resolve_send_identity`` so
    the two paths cannot drift apart: a handle carrying a newline or control
    character cannot inject into bus records or log lines.
    """
    return "".join(c for c in handle if c.isprintable())[:64].strip()


async def _authorize_bus_read(request: Request) -> str | None:
    """Gate a bus-read request and resolve the credential to forward upstream.

    Admin (session cookie or local token) is allowed unconditionally -- the
    middleware has already set request.state.is_admin for those.  Otherwise the
    caller must present a registry JWT holding an active ``a2a_receive`` grant;
    check_agent_scope raises 401 (bad/malformed token) or 403 (valid token but
    not active / missing scope) and returns None only when no Bearer header is
    present, which is rejected here as 403 (fail closed).

    Returns the credential the upstream bus call must carry, or None when no
    credential may travel (an admin caller with no service identity token yet):
    the read then goes on as today.  A token that failed the check above never
    reaches this return path -- check_agent_scope has already raised.
    """
    if getattr(request.state, "is_admin", False):
        return _controller_service_token(request)
    caller = await check_agent_scope(request, "a2a_receive")
    if caller is None:
        raise HTTPException(status_code=403, detail="forbidden")
    # The caller's OWN registry JWT, verbatim: the bus verifies the signature
    # over the exact bytes it was signed with, so normalising it here (same
    # rule as _bearer_token on the send path) would turn a verifiable read
    # into a rejected one.
    return _bearer_token(request)


def _controller_service_token(request: Request) -> str | None:
    """This controller's own service identity token, or None.

    Admin-session and host-local-token callers have no bus-verifiable credential
    of their own (a session cookie and the host local token are not registry
    JWTs), so the proxy presents the controller's SERVICE identity instead --
    never the user's session cookie, which the bus could not verify anyway.
    None means no service token is available (not minted, expired or
    unreadable): the read then goes on as today, without a credential.  The
    token is never logged.
    """
    from tinyagentos.agent_registry_store import verify_registry_token
    from tinyagentos.controller_service_identity import controller_token_path

    # Resolve app state from the scope, not request.app: a directly-constructed
    # Request (some tests call bus_stream with a bare scope) has no "app" key,
    # and request.app would raise KeyError there. No app state means no service
    # token is available, so the read goes on as today.
    app = request.scope.get("app")
    state = getattr(app, "state", None)
    if state is None:
        return None
    data_dir = getattr(state, "data_dir", None)
    keypair = getattr(state, "agent_registry_keypair", None)
    if data_dir is None or keypair is None:
        return None
    try:
        raw = controller_token_path(data_dir).read_text(encoding="utf-8").strip()
        claims = verify_registry_token(raw, keypair[1])
    except (OSError, ValueError):
        return None
    sub = claims.get("sub")
    if not raw or not isinstance(sub, str) or not sub:
        return None
    return raw


def _bus_read_headers(request: Request, credential: str | None) -> dict[str, str]:
    """Authorization header for the upstream bus READ, or {} when none travels.

    Same crossing rule as the send path (_credential_may_cross): the credential
    rides https:// anywhere, or http:// only on a loopback host; a non-loopback
    http destination withholds it (the read continues without a credential).
    httpx read clients are constructed with follow_redirects=False, so a token
    never rides a redirect to another host either.
    """
    if not credential:
        return {}
    bus = _bus_url()
    if not _credential_may_cross(bus):
        logger.warning(
            "A2A bus read credential withheld for non-loopback http destination %s",
            bus,
        )
        return {}
    return {"Authorization": f"Bearer {credential}"}


@router.get("/api/a2a/bus/channels")
async def bus_channels(request: Request):
    """List coordination-bus channels, sorted by last activity (newest first).

    Authorized readers: an admin session, the host local token, or an active
    agent registry JWT holding the ``a2a_receive`` scope.

    On any bus error (timeout / connection refused / non-200) this returns an
    empty list with ``available: false`` and HTTP 200, so the frontend can show
    a clean offline state rather than crashing.
    """
    credential = await _authorize_bus_read(request)
    headers = _bus_read_headers(request, credential)
    bus = _bus_url()
    try:
        async with httpx.AsyncClient(
            timeout=5.0, follow_redirects=False
        ) as client:
            resp = await client.get(f"{bus}/a2a/channels", headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001 (degrade to an offline state)
        logger.warning("A2A bus channels fetch failed (%s): %s", bus, exc)
        return JSONResponse({"channels": [], "available": False}, status_code=200)

    channels = data.get("channels", []) if isinstance(data, dict) else []
    channels = sorted(
        channels,
        key=lambda c: c.get("last_ts", 0) or 0,
        reverse=True,
    )
    return {"channels": channels, "available": True}


# Query params this endpoint understands.  Anything else is a 400 rather than a
# silent no-op: an ignored cursor param is indistinguishable from a cursor that
# works, so a reader that passes `since_id=` believes it is reading incrementally
# while it re-reads the whole window forever.  Measured on the live proxy before
# this changed: `since_id=2430` returned 500 messages starting at id 1890.
_MESSAGES_PARAMS = frozenset({"channel", "thread", "limit", "since"})

# Selectors meaning "every thread", not one named channel.  `all` is the idiom
# the raw bus and `taosmd a2a-watch` document, and it exists precisely so a
# reader cannot miss a thread created after it started.  Forwarded here as "omit
# the thread param", which is how the bus itself spells all-threads.
_ALL_CHANNELS = frozenset({"all", "*"})

_STREAM_PARAMS = frozenset({"channel", "since"})


@router.get("/api/a2a/bus/messages")
async def bus_messages(request: Request):
    """Read messages from the bus, oldest-first as the bus returns them.

    Authorized readers: an admin session, the host local token, or an active
    agent registry JWT holding the ``a2a_receive`` scope.

    ``channel`` is required and maps to the bus ``thread`` query param;
    ``thread`` is accepted as an alias because that is the raw bus's own name
    for it.  ``channel=all`` (or ``*``) reads every thread.  ``limit`` is clamped
    to 1..500.  ``since`` is the cursor and is a message ``ts`` (a float), NOT an
    id -- it is forwarded verbatim and the bus replays everything after it.
    ``since <= 0`` means "read from the beginning" and is omitted upstream.
    Any other query param is a 400.  A bus-side 4xx error surfaces with the
    bus's status and message; only genuine outages (connection failure, 5xx)
    return ``available: false`` with HTTP 200.

    A named channel that the bus does not know is reported as ``channel_known:
    false`` alongside the empty list.  Channels on this bus exist only once
    something has been posted to them, so an unknown name and a channel nobody
    has written to yet are the same state -- but a reader that quietly gets a
    200 and nothing else cannot tell a typo from a quiet channel, and stays
    silent forever believing it is connected.
    """
    credential = await _authorize_bus_read(request)
    headers = _bus_read_headers(request, credential)

    unknown = sorted(set(request.query_params.keys()) - _MESSAGES_PARAMS)
    if unknown:
        return JSONResponse(
            {
                "error": f"unknown query parameter(s): {', '.join(unknown)}",
                "accepted": sorted(_MESSAGES_PARAMS),
                "hint": "the cursor is 'since' and takes a message ts (float), not an id",
            },
            status_code=400,
        )

    # `thread` is an alias for `channel`, so passing BOTH with different values
    # has no correct interpretation -- and picking one silently drops the other,
    # which is the same "ignored param reads as a working one" failure this
    # endpoint is being fixed for.  Identical values are harmless and allowed.
    chan_param = request.query_params.get("channel") or ""
    thread_param = request.query_params.get("thread") or ""
    if chan_param and thread_param and chan_param != thread_param:
        return JSONResponse(
            {
                "error": (
                    "channel and thread are the same parameter and disagree: "
                    f"channel={chan_param!r} thread={thread_param!r}"
                ),
                "hint": "pass one of them, not both",
            },
            status_code=400,
        )
    channel = chan_param or thread_param
    if not channel:
        return JSONResponse({"error": "channel required"}, status_code=400)

    try:
        limit = int(request.query_params.get("limit", 100))
    except ValueError:
        return JSONResponse({"error": "limit must be an integer"}, status_code=400)
    limit = max(1, min(500, limit))

    since_raw = request.query_params.get("since")
    params: dict = {"limit": limit}
    if channel not in _ALL_CHANNELS:
        params["thread"] = channel
    if since_raw is not None:
        try:
            since_val = float(since_raw)
        except ValueError:
            return JSONResponse(
                {"error": "since must be a message ts (float), not an id"},
                status_code=400,
            )
        # float() happily accepts "nan", "inf" and "-inf".  A NaN cursor makes
        # every comparison on the bus side false, so the reader gets a silent
        # empty window forever and a 200 confirming it -- the exact failure this
        # endpoint is being fixed for, reintroduced through the validator.
        if not math.isfinite(since_val):
            return JSONResponse(
                {"error": "since must be a finite message ts (float), not an id"},
                status_code=400,
            )
        # since <= 0 means "read from the beginning": omit the cursor upstream.
        # The raw bus rejects since=0 with 400; we normalise it here so a new
        # agent can pass since=0 and get the full history.
        if since_val > 0:
            params["since"] = since_val

    bus = _bus_url()
    try:
        async with httpx.AsyncClient(
            timeout=5.0, follow_redirects=False
        ) as client:
            resp = await client.get(
                f"{bus}/a2a/messages",
                params=params,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        # 4xx from the bus is a client error (bad cursor, unknown channel, etc.):
        # surface it with the bus's status and message so the caller can react.
        # 5xx and transport errors are real outages: degrade to available:false.
        status = exc.response.status_code
        if 400 <= status < 500:
            try:
                err_data = exc.response.json()
                message = err_data.get("error", str(exc))
            except Exception:
                message = str(exc)
            return JSONResponse(
                {"error": message, "status": status, "available": True},
                status_code=status,
            )
        logger.warning("A2A bus messages fetch failed (%s): %s", bus, exc)
        return JSONResponse({"messages": [], "available": False}, status_code=200)
    except Exception as exc:  # noqa: BLE001 (degrade to an offline state)
        logger.warning("A2A bus messages fetch failed (%s): %s", bus, exc)
        return JSONResponse({"messages": [], "available": False}, status_code=200)

    messages = data.get("messages", []) if isinstance(data, dict) else []
    body: dict = {"messages": messages, "available": True}

    # Only pay for the channel lookup when the answer is empty AND a specific
    # channel was named -- that is the only case where "no messages" is
    # ambiguous, and it keeps the normal read at one bus call.
    if not messages and channel not in _ALL_CHANNELS:
        body["channel_known"] = await _channel_exists(bus, channel, headers)
    return body


async def _channel_exists(
    bus: str, channel: str, headers: dict[str, str] | None = None
) -> bool:
    """True if *channel* appears in the bus channel list.

    This probe is a bus READ too, so it carries the same credential as the
    messages read that triggered it (``headers``), ready for the bus read-gate
    enforce mode.  Fails OPEN (returns True) when the channel list cannot be
    fetched: an unreachable bus must not be reported to the caller as "your
    channel name is wrong", which would send them chasing a typo that does not
    exist.
    """
    try:
        async with httpx.AsyncClient(
            timeout=5.0, follow_redirects=False
        ) as client:
            resp = await client.get(f"{bus}/a2a/channels", headers=headers or None)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("A2A bus channel probe failed (%s): %s", bus, exc)
        return True
    # Fail open on a payload we cannot read, not just on a transport failure.
    # A 200 carrying an error body (or anything that is not the channel list)
    # would otherwise leave `channels` empty and report every channel as
    # unknown -- an accusation of a typo, generated by a bus-side fault, which
    # is precisely the false alarm this probe exists to avoid.
    if not isinstance(data, dict) or "channels" not in data:
        logger.warning(
            "A2A bus channel probe got an unreadable payload from %s: %r", bus, data
        )
        return True
    channels = data.get("channels") or []
    # The bus spells it "channel" in this payload (verified against the live bus:
    # {"channels":[{"channel":"build","members":[...],...}]}) while the SAME
    # concept is "thread" on /a2a/messages. Accept both rather than trust one
    # spelling; an empty name set here would silently report every channel as
    # unknown, which is the exact false alarm this function exists to avoid.
    names = {
        (c.get("channel") or c.get("name") or c.get("thread")) if isinstance(c, dict) else c
        for c in channels
    }
    return channel in names


@router.get("/api/a2a/bus/stream")
async def bus_stream(
    request: Request,
    channel: str = "",
):
    """Authenticated SSE proxy to the raw bus stream.

    Mirrors the existing messages proxy's auth gate exactly: an admin session,
    the host local token, or an active agent registry JWT holding ``a2a_receive``
    (fail closed). It holds ONE upstream SSE connection to the bus per client and
    relays events verbatim, injecting a ``: ping`` heartbeat comment every 25s so
    idle streams are distinguishable from dead ones and intermediaries do not reap
    them. The raw :7900 bus is never exposed directly.

    ``channel`` maps to the bus ``thread`` query param. Omitting it (or passing
    ``channel=*``) subscribes to ALL threads: no ``thread`` param is forwarded
    upstream, so the bus streams events from every thread. ``since`` is the cursor
    and is a message ``ts`` (a float), NOT an id -- any other query param is a 400.
    """
    credential = await _authorize_bus_read(request)
    headers = _bus_read_headers(request, credential)

    unknown = sorted(set(request.query_params.keys()) - _STREAM_PARAMS)
    if unknown:
        return JSONResponse(
            {
                "error": f"unknown query parameter(s): {', '.join(unknown)}",
                "accepted": sorted(_STREAM_PARAMS),
                "hint": "the cursor is 'since' and takes a message ts (float), not an id",
            },
            status_code=400,
        )

    params: dict = {}
    # Manual since parsing: FastAPI's `since: float | None = None` annotation
    # causes non-numeric values like `?since=abc` to trigger a 422 instead of
    # the project-consistent 400 seen on /messages. Parse from query params first.
    since_raw = request.query_params.get("since")
    if since_raw is not None:
        try:
            since_val = float(since_raw)
        except ValueError:
            return JSONResponse(
                {"error": "since must be a message ts (float), not an id"},
                status_code=400,
            )
        # float() happily accepts "nan", "inf" and "-inf".  A NaN cursor makes
        # every comparison on the bus side false, so the reader gets a silent
        # empty window forever and a 200 confirming it -- the exact failure this
        # endpoint is being fixed for, reintroduced through the validator.
        if not math.isfinite(since_val):
            return JSONResponse(
                {"error": "since must be a finite message ts (float), not an id"},
                status_code=400,
            )
        params["since"] = since_val

    # An empty channel or "*" means "all threads": omit the thread param
    # upstream so the bus streams every thread. NOTE: when per-channel bus ACLs
    # land (card tsk-dp6fyv), an all-threads subscriber must receive ONLY the
    # threads it is allowed to read, not everything -- filter here, not at the
    # bus. This is the line a future change will get wrong.
    all_threads = channel == "" or channel == "*"
    if not all_threads:
        params["thread"] = channel
    bus = _bus_url()

    async def event_stream():
        try:
            async with httpx.AsyncClient(
                timeout=None, follow_redirects=False
            ) as client:
                async with client.stream(
                    "GET",
                    f"{bus}/a2a/stream",
                    params=params,
                    headers=headers,
                ) as upstream:
                    it = upstream.aiter_lines().__aiter__()
                    heartbeat = asyncio.create_task(
                        _stream_sleep(_STREAM_HEARTBEAT_SEC)
                    )
                    next_line = asyncio.ensure_future(it.__anext__())
                    try:
                        while True:
                            done, pending = await asyncio.wait(
                                {next_line, heartbeat},
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                            if heartbeat in done:
                                yield ": ping\n\n"
                                heartbeat = asyncio.create_task(
                                    _stream_sleep(_STREAM_HEARTBEAT_SEC)
                                )
                            if next_line in done:
                                try:
                                    line = next_line.result()
                                except StopAsyncIteration:
                                    break
                                if line != "":
                                    yield f"{line}\n\n"
                                next_line = asyncio.ensure_future(it.__anext__())
                            if await request.is_disconnected():
                                break
                    finally:
                        heartbeat.cancel()
                        next_line.cancel()
        except Exception as exc:  # noqa: BLE001 (surface a final SSE comment)
            logger.warning("A2A bus stream proxy failed (%s): %s", bus, exc)
            yield ": stream error\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


async def _stream_sleep(secs: float) -> None:
    """Sleep for *secs*; cancelled cleanly when a real event arrives first."""
    await asyncio.sleep(secs)


class BusSendBody(BaseModel):
    """A message to post to a coordination-bus thread.

    ``from_`` (JSON key ``from``) is honored ONLY for admin callers, so an
    operator can post as any handle. For an agent-token caller it is ignored and
    the ``from`` is derived from the agent's own registry identity -- one agent
    can never post as another.
    """

    thread: str
    body: str
    reply_to: int | None = None
    from_: str | None = Field(default=None, alias="from")

    model_config = {"populate_by_name": True}


@dataclass(frozen=True)
class _BusIdentity:
    """Who a bus send is attributed to, and the credential that proves it.

    ``from_handle`` is the value the bus records as the message author.
    ``credential`` is the caller's OWN registry JWT, forwarded to the bus so the
    bus can verify the author against the registry instead of trusting the
    request body. ``None`` means this caller presents no bus-verifiable
    credential (an admin session, or a human assertion whose spelling the bus
    does not resolve yet) -- the proxy still authorizes the caller, but the bus
    has nothing to check, which is the pre-existing state for those callers.
    """

    from_handle: str
    credential: str | None = None


def _bearer_token(request: Request) -> str | None:
    """Return the caller's raw Bearer credential, or None when absent.

    Returned VERBATIM: it is forwarded to the bus, which verifies the signature
    over the exact bytes it was signed with. Normalising it here (trimming
    interior characters, re-encoding) would invalidate the signature and turn a
    verifiable send into a rejected one.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None
    return auth_header[7:].strip() or None


async def _resolve_send_identity(
    request: Request, body_from: str | None
) -> _BusIdentity:
    """Return the identity (and credential) authorized for this send, or raise.

    - Admin (session cookie or local token): may set an explicit ``from``
      (operator posts as any handle); defaults to ``@operator`` when omitted.
      No credential is forwarded: an admin credential is a session cookie or the
      host local token, neither of which the bus can verify, and the local token
      is admin-equivalent ON THIS CONTROLLER -- handing it to another service
      would widen its blast radius for no authentication gain.
    - Otherwise the caller must present a registry JWT holding an active
      ``a2a_send`` grant (agent) or a valid human-principal token. The ``from``
      is DERIVED from the credential for both principal types; a client-supplied
      ``from`` is ignored, so neither an agent nor a human can spoof another
      identity. ``check_agent_scope`` raises 401/403; ``check_human_identity``
      raises 401/403; a missing Bearer header returns None from both and is
      rejected here as 403 (fail closed).
    """
    if getattr(request.state, "is_admin", False):
        handle = _sanitise_handle(body_from or "")
        return _BusIdentity(handle or "@operator")

    caller = await check_agent_scope(request, "a2a_send")
    if caller is not None:
        registry = getattr(request.app.state, "agent_registry", None)
        record = await registry.get(caller) if registry is not None else None
        handle = ((record or {}).get("handle") or "").strip()
        if not handle:
            # Kept deliberately: a registry record with no handle is an
            # incomplete bus identity (the handle is what every reader and the
            # alias layer resolves, taOS #2156), and relaxing an access
            # condition is not this change's business.
            raise HTTPException(status_code=403, detail="agent has no bus handle")
        # Attribute the message to the registry ``canonical_id`` (the token's
        # ``sub``), not to the display handle. The bus derives identity from the
        # credential: it verifies the signature and then requires
        # ``token sub == from``. A handle-spelled ``from`` can never satisfy
        # that, so an authenticated agent's post would still be recorded as
        # unverifiable -- the exact gap this closes. The readable handle is
        # resolved from the same identity for display (taOS #2156).
        return _BusIdentity(caller, _bearer_token(request))

    human_id = await check_human_identity(request)
    if human_id is not None:
        auth = getattr(request.app.state, "auth", None)
        user = auth.get_user_by_id(human_id) if auth else None
        if not (user or {}).get("username"):
            raise HTTPException(status_code=403, detail="human has no username")
        # ``from`` is the assertion's ``sub`` (``human:<user_id>``), so the
        # bus's from == sub rule holds and the assertion is forwarded as the
        # proof. The UI maps the handle to a display name.
        return _BusIdentity(human_handle(human_id), _bearer_token(request))

    raise HTTPException(status_code=403, detail="forbidden")


@router.post("/api/a2a/bus/send")
async def bus_send(request: Request, body: BusSendBody):
    """Post a message to a coordination-bus thread as the authenticated identity.

    Authorized senders: an admin session / host local token (may set ``from``),
    or an active agent registry JWT holding the ``a2a_send`` scope (``from`` is
    forced to the agent's own registry identity). This is the authenticated
    write path so agents post as themselves instead of sharing the owner's
    account.

    An agent caller's registry JWT is forwarded to the bus, and the ``from`` it
    accompanies is the SAME identity the token proves (the registry
    ``canonical_id``). Those two travel together or not at all: the bus checks
    the signature and then requires ``token sub == from``, so forwarding the
    credential under a different spelling would be presenting a proof that
    cannot match its own claim.

    Unlike the read endpoints, a bus failure surfaces as 502: a caller must know
    when its message did not land.
    """
    identity = await _resolve_send_identity(request, body.from_)

    thread = body.thread.strip()
    text = body.body.strip()
    if not thread or not text:
        return JSONResponse({"error": "thread and body required"}, status_code=400)
    # reply_to is a bus message id (a SQLite rowid): must be a positive integer
    # within the signed-64-bit id space. The bus owns id existence; the proxy
    # only rejects values that could never be a real id.
    if body.reply_to is not None and not (0 < body.reply_to <= 2**63 - 1):
        return JSONResponse(
            {"error": "reply_to must be a positive message id"}, status_code=400
        )

    payload: dict = {
        "from": identity.from_handle,
        "thread": thread,
        "body": text,
    }
    if body.reply_to is not None:
        payload["reply_to"] = body.reply_to

    headers: dict[str, str] = {}
    credential_forwarded = False
    if identity.credential:
        bus = _bus_url()
        if _credential_may_cross(bus):
            headers["Authorization"] = f"Bearer {identity.credential}"
            credential_forwarded = True
        else:
            logger.warning(
                "A2A bus credential withheld for non-loopback http destination %s",
                bus,
            )

    bus = _bus_url()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{bus}/a2a/send", json=payload, headers=headers or None
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("A2A bus send failed (%s): %s", bus, exc)
        raise HTTPException(status_code=502, detail="a2a bus unavailable")

    return {"ok": True, "from": identity.from_handle, "message": data, "credential_forwarded": credential_forwarded}


@router.post("/api/a2a/bus/human-assertion")
async def issue_human_assertion(
    request: Request,
    _user: CurrentUser = Depends(current_user),
):
    """Issue a short-lived signed assertion for the signed-in human.

    Minted ONLY for a human session (the session cookie). A per-agent local
    token, the host local token, a device bearer and a registry JWT are all
    refused with 403: agents and scripts can never obtain a ``human`` principal.

    The assertion is a compact EdDSA JWT (same format and key as agent registry
    tokens) with ``principal_type="human"``, ``sub="human:<user_id>"``, integer
    ``iat``/``exp`` (10 minutes) and ``aud`` = the configured bus id
    (``a2a.bus_id`` or env ``TAOS_A2A_BUS_ID``). With no bus id configured it
    answers 503 and never mints an assertion without ``aud``. Present it as
    ``Authorization: Bearer <assertion>`` to the bus proxies; clients keep it in
    memory only and refresh at 2/3 of its life or on a 401.
    """
    if getattr(request.state, "via", None) != "session":
        raise HTTPException(
            status_code=403, detail="human assertions require a human session"
        )
    bus_id = configured_bus_id(getattr(request.app.state, "config", None))
    if not bus_id:
        raise HTTPException(status_code=503, detail="bus id not configured")
    auth = getattr(request.app.state, "auth", None)
    if auth is None:
        raise RuntimeError("auth store not on app.state")
    user = auth.get_user_by_id(_user.user_id)
    if user is None:
        raise HTTPException(status_code=403, detail="forbidden")

    priv, _pub = request.app.state.agent_registry_keypair
    return {"assertion": mint_human_assertion(_user.user_id, priv, bus_id)}
