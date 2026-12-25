"""Worker side of the cluster worker link (design D1, D5, section 3).

After registration the worker agent keeps ONE websocket open to its
controller. The upgrade is signed with the pairing key; the first exchange
inside the socket is the controller's identity proof, checked against the
pinned hub fingerprint (worker/link_pin.py) before anything is served. Then
the controller's requests are answered through a pluggable handler: an async
callable taking a :class:`LinkRequest` and returning a :class:`LinkResponse`.
The default handler answers 404 for every service; the service gate is a
later card. The heartbeat loop never waits on this link.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterable, Awaitable, Callable
from urllib.parse import quote

from tinyagentos.cluster.link_frames import (
    CLOSE_PROOF,
    CLOSE_PROTOCOL,
    CLOSE_REPLACED,
    NONCE_HEADER,
    FrameError,
    LinkSettings,
    decode_control,
    encode_control,
    link_path,
    ready_mac,
    session_proof_nonce,
)
from tinyagentos.worker.link_pin import load_pin, pin_matches, save_pin
from tinyagentos.worker.link_streams import StreamServer
from tinyagentos.worker.pairing import controller_proof_fingerprint, sign_request_headers

logger = logging.getLogger(__name__)

BACKOFF_CAP_S = 30.0
PROOF_TIMEOUT_S = 15.0
STABLE_S = 30.0  # a link must stay up this long before the backoff resets
_CHALLENGE_RE = re.compile(r"^[0-9a-f]{32,128}$")


class LinkClosed(Exception):
    def __init__(self, code: int = 1006):
        super().__init__(f"worker link closed ({code})")
        self.code = code


class LinkRefused(Exception):
    def __init__(self, status: int):
        super().__init__(f"worker link upgrade refused with HTTP {status}")
        self.status = status


@dataclass
class LinkRequest:
    stream: int
    method: str
    service: str            # first path segment: the service id (``_worker`` is reserved)
    path: str               # the rest of the path, still percent-encoded as sent
    query: str              # the raw query string, unchanged
    headers: list = field(default_factory=list)  # [[name, value], ...]
    body: bytes = b""
    timeout_s: float | None = None


@dataclass
class LinkResponse:
    status: int
    headers: dict | list = field(default_factory=dict)
    body: bytes | AsyncIterable[bytes] = b""


Handler = Callable[[LinkRequest], Awaitable[LinkResponse]]


async def not_found_handler(req: LinkRequest) -> LinkResponse:
    """Stub until the service gate lands: every service is unknown."""
    return LinkResponse(404, {"content-type": "application/json"}, b'{"error":"no such service on this worker"}')


def signed_upgrade_headers(key: bytes, name: str, nonce: str | None = None) -> dict:
    """HMAC headers for the link upgrade: ``GET <link path>`` over the nonce."""
    from tinyagentos.cluster.link_frames import upgrade_signed_body

    nonce = nonce or secrets.token_hex(32)
    headers = sign_request_headers(key, name, "GET", link_path(name), upgrade_signed_body(nonce))
    headers[NONCE_HEADER] = nonce
    return headers


def link_ws_url(controller_url: str, name: str) -> str:
    base = controller_url.rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base[len("https://"):]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://"):]
    return base + link_path(quote(name, safe=""))


class WorkerLink:
    def __init__(self, controller_url: str, name: str, key: bytes | Callable[[], bytes | None], state_dir: Path, *,
                 handler: Handler | None = None, connect=None, sleep=asyncio.sleep,
                 jitter: Callable[[], float] | None = None, settings: LinkSettings | None = None,
                 clock: Callable[[], float] = time.monotonic, service_gate=None):
        self.controller_url, self.name, self._key = controller_url, name, key
        self._state_dir = Path(state_dir)
        self._handler = handler or not_found_handler
        self._connect = connect or websocket_connect
        self._sleep = sleep
        self._clock = clock
        self._jitter = jitter or random.random
        self.settings = settings or LinkSettings()
        self._running = True
        self._verified = False
        self._up_since = 0.0
        self._service_gate = service_gate

    def stop(self) -> None:
        self._running = False

    async def run(self) -> None:
        """Keep the link up: reconnect with backoff 1, 2, 4 ... 30 s plus jitter."""
        attempt = 0
        while self._running:
            delay_floor = None
            self._verified = False
            try:
                await self._session()
            except LinkRefused as exc:
                logger.warning("worker link to %s refused (HTTP %s); check pairing and clock",
                               self.controller_url, exc.status)
            except LinkClosed as exc:
                if exc.code == CLOSE_REPLACED:
                    logger.warning("worker link replaced by another connection using the name %r", self.name)
                    delay_floor = BACKOFF_CAP_S
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 -- any failure is a reconnect
                logger.info("worker link to %s failed: %s", self.controller_url, exc)
            if self._verified and self._clock() - self._up_since >= STABLE_S:
                attempt = 0  # only a link that stayed up resets the backoff
            delay = min(BACKOFF_CAP_S, float(2 ** attempt))
            attempt = min(attempt + 1, 16)
            await self._sleep(max(delay, delay_floor or 0) + self._jitter())

    async def _session(self) -> bool:
        key = self._key() if callable(self._key) else self._key
        if not key:
            raise LinkRefused(401)  # not paired (yet): wait on the backoff
        headers = signed_upgrade_headers(key, self.name)
        conn = await self._connect(link_ws_url(self.controller_url, self.name), headers)
        try:
            challenge = await self._verify_controller(conn, key, headers[NONCE_HEADER])
            if challenge is None:
                return False
            await conn.send(encode_control("ready", mac=ready_mac(key, challenge, self.name, headers[NONCE_HEADER])))
            self._verified = True
            self._up_since = self._clock()
            if self._service_gate is not None and hasattr(self._service_gate, "on_link_up"):
                await self._service_gate.on_link_up()
            logger.info("worker link up to %s", self.controller_url)
            await StreamServer(conn, self._handler, self.settings, LinkRequest).serve()
            return True
        finally:
            if self._service_gate is not None and hasattr(self._service_gate, "on_link_down"):
                await self._service_gate.on_link_down()
                # fire dead-man sweep after grace; harmless if link comes back up
                try:
                    grace = max((m.hold_grace_s for m in getattr(self._service_gate, "_manifests", {}).values() if getattr(m, "ctl", None) is not None), default=0)
                except Exception:
                    grace = 0
                if grace > 0:
                    async def _later():
                        await asyncio.sleep(grace + 1)
                        if self._service_gate is not None and hasattr(self._service_gate, "sweep_deadman"):
                            try:
                                await self._service_gate.sweep_deadman()
                            except Exception:
                                logger.warning("dead-man sweep failed", exc_info=True)
                    asyncio.create_task(_later())
            await conn.close(1000)

    async def _verify_controller(self, conn, key: bytes, upgrade_nonce: str) -> str | None:
        """The controller's challenge once its proof verified, else None (link closed)."""
        nonce = secrets.token_hex(32)
        await conn.send(encode_control("hello", nonce=nonce))
        first = await asyncio.wait_for(conn.recv(), PROOF_TIMEOUT_S)
        try:
            frame = decode_control(first) if isinstance(first, str) else None
        except FrameError:
            frame = None
        if frame is None or frame["type"] != "proof":
            logger.warning("worker link: controller sent something other than its proof first; closing")
            await conn.close(CLOSE_PROTOCOL)
            return None
        got = controller_proof_fingerprint(frame, session_proof_nonce(key, nonce, upgrade_nonce))
        challenge = frame.get("challenge")
        if got is None or not isinstance(challenge, str) or not _CHALLENGE_RE.match(challenge):
            logger.warning("worker link: controller identity proof did not verify; closing")
            await conn.close(CLOSE_PROOF)
            return None
        try:
            pinned = load_pin(self._state_dir)
        except ValueError as exc:
            logger.error("worker link: %s; refusing every controller until it is fixed or the worker re-pairs", exc)
            await conn.close(CLOSE_PROOF)
            return None
        if pinned is None:
            save_pin(self._state_dir, got)
            logger.info("worker link: pinned controller fingerprint %s (one-time migration: this worker "
                        "was paired before pinning existed)", got)
        elif not pin_matches(pinned, got):
            logger.warning("worker link: controller fingerprint %s does not match the pinned %s; refusing "
                           "(re-pair this worker to trust a different controller)", got, pinned)
            await conn.close(CLOSE_PROOF)
            return None
        return challenge


async def websocket_connect(url: str, headers: dict):
    """Open the real socket (not exercised by the in-process tests)."""
    from tinyagentos.worker.link_ws import open_websocket
    return await open_websocket(url, headers)
