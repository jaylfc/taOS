"""``/api/cluster/workers/{name}/link``: the worker link websocket.

Order of the handshake, every step mandatory:

1. The upgrade is signed with the worker's pairing key over
   ``GET <path>`` and a hash of the ``X-TAOS-Nonce`` header; the signed name
   must equal ``{name}``; a nonce is accepted once inside the 300 s window.
   Anything else is refused 401 before the socket is accepted.
2. The worker sends ``hello{nonce}``; the controller answers ``proof``: its
   hub identity signature over ``session_proof_nonce(pairing key, hello
   nonce, upgrade nonce)``, so the proof is specific to this link and cannot
   be fetched from the unauthenticated HTTP identity-proof endpoint.
3. The worker checks the proof against its pinned fingerprint and sends
   ``ready``. Only then is the link registered, so nothing is forwarded in
   either direction before the worker has verified the controller.

The session cookie gate does not apply (websocket scopes pass the HTTP
middleware); this handler's HMAC check is the only gate, like the other
worker routes.
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import re

from fastapi import APIRouter, WebSocket
from fastapi.responses import JSONResponse

from tinyagentos.cluster.link_frames import (
    CLOSE_PROTOCOL,
    CLOSE_REVOKED,
    NONCE_HEADER,
    FrameError,
    decode_control,
    encode_control,
    link_path,
    session_proof_nonce,
    upgrade_body_hash,
)
from tinyagentos.cluster.worker_auth import verify_worker_hmac_headers
from tinyagentos.cluster.worker_link_session import ControllerLink

logger = logging.getLogger(__name__)
router = APIRouter()

HANDSHAKE_TIMEOUT_S = 15.0
_NONCE_RE = re.compile(r"^[0-9a-f]{32,128}$")


async def _authenticate(ws: WebSocket, name: str, registry) -> tuple[str | None, bytes | None, str]:
    """``(None, key, nonce)`` when the signed upgrade is valid and fresh,
    else ``(refusal code, None, "")``."""
    h = ws.headers
    signed_name = h.get("x-taos-worker-name", "").strip()
    nonce = h.get(NONCE_HEADER.lower(), "").strip()
    if signed_name != name:
        return "name_mismatch", None, ""
    if not _NONCE_RE.match(nonce):
        return "bad_nonce", None, ""
    if ws.scope.get("path") != link_path(name):
        return "bad_path", None, ""
    pairing = getattr(ws.app.state, "cluster_pairing", None)
    key = await pairing.get_signing_key(name) if pairing is not None else None
    failure = verify_worker_hmac_headers(
        signed_name, h.get("x-taos-timestamp", "").strip(), h.get("x-taos-signature", "").strip(),
        "GET", link_path(name), upgrade_body_hash(nonce), key,
    )
    if failure is not None:
        return failure[0], None, ""
    if not registry.nonces.add(name, nonce):
        return "replayed_nonce", None, ""
    return None, key, nonce


async def _still_paired(ws: WebSocket, name: str, key: bytes) -> bool:
    """Re-read the key just before attaching: a revoke or block that landed
    while the handshake ran finds no link to drop, so it is checked here."""
    pairing = getattr(ws.app.state, "cluster_pairing", None)
    current = await pairing.get_signing_key(name) if pairing is not None else None
    return current is not None and hmac.compare_digest(current, key)


async def _deny(ws: WebSocket, code: str) -> None:
    if "websocket.http.response" in ws.scope.get("extensions", {}):
        await ws.send_denial_response(JSONResponse({"error": "worker link refused", "code": code}, status_code=401))
    else:
        await ws.close(code=1008)


async def _handshake(ws: WebSocket, registry, key: bytes, upgrade_nonce: str) -> bool:
    hello = decode_control(await asyncio.wait_for(ws.receive_text(), HANDSHAKE_TIMEOUT_S))
    nonce = hello.get("nonce")
    if hello["type"] != "hello" or not isinstance(nonce, str) or not _NONCE_RE.match(nonce):
        raise FrameError("first frame must be hello{nonce}")
    # Signed over a nonce bound to this link and the pairing key, never the bare hello nonce.
    proof = registry.proof(session_proof_nonce(key, nonce, upgrade_nonce))
    await ws.send_text(encode_control("proof", **proof))
    ready = decode_control(await asyncio.wait_for(ws.receive_text(), HANDSHAKE_TIMEOUT_S))
    if ready["type"] != "ready":
        raise FrameError("worker did not confirm the proof")
    return True


@router.websocket("/api/cluster/workers/{name}/link")
async def worker_link(websocket: WebSocket, name: str):
    registry = websocket.app.state.worker_links
    refusal, key, upgrade_nonce = await _authenticate(websocket, name, registry)
    if refusal is not None:
        logger.warning("worker link upgrade for %r refused: %s", name, refusal)
        await _deny(websocket, refusal)
        return
    await websocket.accept()
    link = ControllerLink(name, websocket, registry.settings, registry.new_conn_id())
    attached = False
    try:
        await _handshake(websocket, registry, key, upgrade_nonce)
        if not await _still_paired(websocket, name, key):
            logger.warning("worker link %s: pairing revoked during the handshake", name)
            await link.close(CLOSE_REVOKED)
            return
        old = registry.attach(link)
        attached = True
        if old is not None:
            await registry.close_replaced(old)
        logger.info("worker link %s up (conn %s)", name, link.conn_id)
        while True:
            msg = await websocket.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("text") is not None:
                await link.feed_text(msg["text"])
            elif msg.get("bytes") is not None:
                await link.feed_bytes(msg["bytes"])
    except (FrameError, ValueError, asyncio.TimeoutError) as exc:
        logger.warning("worker link %s (conn %s) protocol error: %s", name, link.conn_id, exc)
        await link.close(CLOSE_PROTOCOL)
    except Exception:  # noqa: BLE001 -- disconnects surface as several exception types
        logger.debug("worker link %s (conn %s) ended", name, link.conn_id, exc_info=True)
    finally:
        registry.detach(link)
        if attached:
            logger.info("worker link %s (conn %s) down", name, link.conn_id)
