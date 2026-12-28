"""In-process harness for the cluster worker link tests.

``Bridge`` is the worker link's ``connect`` seam: instead of dialling a real
socket it runs the controller's ASGI app on a websocket scope in the SAME
event loop and hands the worker a connection backed by two queues. Nothing
touches the network. Product modules are imported lazily so a missing module
reads as a failing test, not a collection error.
"""
from __future__ import annotations

import asyncio
import hashlib
from urllib.parse import unquote, urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def make_identity():
    """A controller hub identity: (proof_builder, fingerprint)."""
    from tinyagentos.hub.identity import pairing_proof_message

    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    fp = hashlib.sha256(bytes.fromhex(pub)).hexdigest()

    def build(nonce: str) -> dict:
        sig = key.sign(pairing_proof_message(nonce)).hex()
        return {"fingerprint": fp, "signing_pubkey": pub, "signature": sig}

    return build, fp


class FakePairing:
    def __init__(self, keys: dict[str, bytes]):
        self.keys = dict(keys)

    async def get_signing_key(self, name: str):
        return self.keys.get(name)


def make_controller(proof_builder, keys: dict[str, bytes], settings=None):
    from fastapi import FastAPI

    from tinyagentos.cluster.link_frames import LinkSettings
    from tinyagentos.cluster.worker_link import WorkerLinkRegistry, set_registry
    from tinyagentos.routes.cluster_link import router

    app = FastAPI()
    app.include_router(router)
    app.state.cluster_pairing = FakePairing(keys)
    registry = WorkerLinkRegistry(settings=settings or LinkSettings(), proof_builder=proof_builder)
    app.state.worker_links = registry
    set_registry(registry)
    return app, registry


class ClientConn:
    """The worker's end of an in-memory websocket."""

    def __init__(self, to_app: asyncio.Queue, to_client: asyncio.Queue, task, log):
        self._to_app, self._to_client, self._task, self.log = to_app, to_client, task, log
        self.closed_code: int | None = None

    async def send(self, data) -> None:
        from tinyagentos.worker.link import LinkClosed

        if self.closed_code is not None:
            raise LinkClosed(self.closed_code)
        if isinstance(data, (bytes, bytearray)):
            self.log.append(("w2c", len(data)))
            await self._to_app.put({"type": "websocket.receive", "bytes": bytes(data)})
        else:
            await self._to_app.put({"type": "websocket.receive", "text": data})

    async def recv(self):
        from tinyagentos.worker.link import LinkClosed

        if self.closed_code is not None:
            raise LinkClosed(self.closed_code)
        msg = await self._to_client.get()
        if msg["type"] == "websocket.send":
            return msg.get("text") if msg.get("text") is not None else msg.get("bytes")
        self.closed_code = int(msg.get("code", 1000))
        raise LinkClosed(self.closed_code)

    async def close(self, code: int = 1000) -> None:
        if self.closed_code is None:
            self.closed_code = code
            await self._to_app.put({"type": "websocket.disconnect", "code": code})

    async def sever(self) -> None:
        """Drop the connection under both ends (a network cut)."""
        await self._to_app.put({"type": "websocket.disconnect", "code": 1006})
        await self._to_client.put({"type": "websocket.close", "code": 1006})


class Bridge:
    """``connect(url, headers)`` seam that drives an ASGI app in-process."""

    def __init__(self, app):
        self.app = app
        self.conns: list[ClientConn] = []
        self.upgrades: list[dict] = []
        self.log: list = []

    async def __call__(self, url: str, headers: dict) -> ClientConn:
        from tinyagentos.worker.link import LinkRefused

        parts = urlsplit(url)
        self.upgrades.append(dict(headers))
        scope = {
            "type": "websocket", "asgi": {"version": "3.0"}, "scheme": "ws",
            "http_version": "1.1", "path": unquote(parts.path), "raw_path": parts.path.encode(),
            "root_path": "", "query_string": parts.query.encode(),
            "headers": [(k.lower().encode(), str(v).encode()) for k, v in headers.items()],
            "server": ("controller.test", 80), "client": ("127.0.0.1", 50000),
            "subprotocols": [], "extensions": {"websocket.http.response": {}}, "state": {},
        }
        to_app: asyncio.Queue = asyncio.Queue()
        to_client: asyncio.Queue = asyncio.Queue()
        await to_app.put({"type": "websocket.connect"})
        task = asyncio.create_task(self.app(scope, to_app.get, to_client.put))
        msg = await to_client.get()
        if msg["type"] == "websocket.accept":
            conn = ClientConn(to_app, to_client, task, self.log)
            self.conns.append(conn)
            return conn
        status = 403
        if msg["type"] == "websocket.http.response.start":
            status = msg["status"]
        await asyncio.wait_for(task, 1)
        raise LinkRefused(status)


def sleeper(record: list, *, block_after: int | None = None):
    """Injected backoff sleep: records each delay, never really waits.

    After ``block_after`` calls it parks forever so a replaced or refused
    worker cannot spin.
    """
    forever = asyncio.Event()

    async def _sleep(delay: float) -> None:
        record.append(delay)
        if block_after is not None and len(record) > block_after:
            await forever.wait()
        await asyncio.sleep(0)

    return _sleep
