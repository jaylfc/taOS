"""Worker link hardening (tsk-aytibe): what a misbehaving worker, an impostor
controller or a revoke during the handshake can and cannot do. In-process
only, same harness as tests/test_worker_link.py."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from helpers.worker_link_harness import Bridge, make_controller, make_identity, sleeper

KEY = bytes(range(32))


def _settings(**kw):
    from tinyagentos.cluster.link_frames import LinkSettings
    return LinkSettings(**kw)


def _client():
    from tinyagentos.cluster.worker_link_transport import make_http_client
    return make_http_client(timeout=httpx.Timeout(5.0, connect=1.0))


async def _raw_link(app, nonce="cd" * 32):
    from tinyagentos.cluster.link_frames import NONCE_HEADER, encode_control
    from tinyagentos.worker.link import signed_upgrade_headers
    headers = signed_upgrade_headers(KEY, "w1")
    raw = await Bridge(app)("ws://controller.test/api/cluster/workers/w1/link", headers)
    await raw.send(encode_control("hello", nonce=nonce))
    proof = json.loads(await asyncio.wait_for(raw.recv(), 1.0))
    proof["upgrade_nonce"] = headers[NONCE_HEADER]
    return raw, proof


def _ready(proof) -> str:
    """The ``ready`` a worker holding KEY sends: it answers the controller's challenge."""
    from tinyagentos.cluster.link_frames import encode_control, ready_mac
    return encode_control("ready", mac=ready_mac(KEY, proof["challenge"], "w1", proof["upgrade_nonce"]))


@pytest.mark.asyncio
async def test_s_misbehaving_worker_cannot_grow_controller_queues(tmp_path):
    from tinyagentos.cluster.link_frames import encode_control, encode_data
    from tinyagentos.cluster.worker_link import WorkerUnreachable
    build, _ = make_identity()
    app, registry = make_controller(build, {"w1": KEY}, settings=_settings(stream_queue=2))
    raw, proof = await _raw_link(app)
    await raw.send(_ready(proof))
    assert await registry.wait_for("w1", 1.0) is not None

    async def answer(flood: bool):
        frame = {}
        while frame.get("type") != "open":  # skip credit and cancel frames of the earlier stream
            frame = json.loads(await raw.recv())
        sid = frame["stream"]
        while json.loads(await raw.recv()) != {"type": "end", "stream": sid}:
            pass
        await raw.send(encode_control("head", stream=sid, status=200, headers=[]))
        for _ in range(5 if flood else 1):  # credit is 2: frames 3-5 break the rule
            await raw.send(encode_data(sid, b"x"))
        if not flood:
            await raw.send(encode_control("head", stream=sid, status=200, headers=[]))

    async with _client() as c:
        flooder = asyncio.create_task(answer(True))
        async with c.stream("GET", "taos-worker://w1/svc-x/a") as r:
            await asyncio.wait_for(flooder, 1.0)
            with pytest.raises(httpx.RemoteProtocolError):
                await asyncio.wait_for(r.aread(), 1.0)
        req = asyncio.create_task(c.get("taos-worker://w1/svc-x/b"))
        await asyncio.wait_for(answer(False), 1.0)
        with pytest.raises(WorkerUnreachable):  # a second head is a protocol error: link closed
            await asyncio.wait_for(req, 1.0)
    assert registry.get("w1") is None



class _Impostor:
    """A server the worker dials that never saw the pairing key. It answers
    hello with the real controller's proof over the bare hello nonce, which is
    exactly what the unauthenticated HTTP identity-proof endpoint hands out."""

    def __init__(self, real_proof):
        self._proof, self._out = real_proof, asyncio.Queue()
        self.closed_code = None

    async def __call__(self, url, headers):
        return self

    async def send(self, data):
        from tinyagentos.cluster.link_frames import encode_control
        frame = json.loads(data) if isinstance(data, str) else {}
        if frame.get("type") == "hello":
            await self._out.put(encode_control("proof", **self._proof(frame["nonce"])))
        elif frame.get("type") == "ready":
            await self._out.put(encode_control("open", stream=1, method="GET", path="/svc-x/steal",
                                               query="", headers=[], timeout_s=None))
            await self._out.put(encode_control("end", stream=1))

    async def recv(self):
        return await self._out.get()

    async def close(self, code=1000):
        if self.closed_code is None:
            self.closed_code = code


@pytest.mark.asyncio
async def test_t_impostor_relaying_the_http_identity_proof_is_refused(tmp_path):
    from tinyagentos.worker.link import LinkResponse, WorkerLink
    from tinyagentos.worker.link_pin import save_pin
    real_build, real_fp = make_identity()
    save_pin(tmp_path, real_fp)
    impostor, called, delays = _Impostor(real_build), [], []

    async def handler(req):
        called.append(req)
        return LinkResponse(200)

    link = WorkerLink("http://controller.test", "w1", KEY, tmp_path, handler=handler, connect=impostor,
                      sleep=sleeper(delays, block_after=0), jitter=lambda: 0.0)
    task = asyncio.create_task(link.run())
    for _ in range(50):
        if delays:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert impostor.closed_code == 4003 and not called


@pytest.mark.asyncio
async def test_u_revoke_during_the_handshake_never_attaches_the_link(tmp_path):
    build, _ = make_identity()
    app, registry = make_controller(build, {"w1": KEY})
    raw, proof = await _raw_link(app)
    assert proof["type"] == "proof"
    del app.state.cluster_pairing.keys["w1"]  # the owner revokes the worker now
    await raw.send(_ready(proof))
    from tinyagentos.worker.link import LinkClosed
    with pytest.raises(LinkClosed) as closed:
        await asyncio.wait_for(raw.recv(), 1.0)
    assert closed.value.code == 4004 and registry.get("w1") is None


class _ProvesThenDrops:
    """A real controller identity that passes the proof, then drops the link at once."""

    def __init__(self, build):
        self._build, self._out, self._upgrade_nonce = build, asyncio.Queue(), ""

    async def __call__(self, url, headers):
        from tinyagentos.cluster.link_frames import NONCE_HEADER
        self._upgrade_nonce = headers[NONCE_HEADER]
        self._out = asyncio.Queue()
        return self

    async def send(self, data):
        from tinyagentos.cluster.link_frames import encode_control, session_proof_nonce
        frame = json.loads(data)
        if frame["type"] == "hello":
            nonce = session_proof_nonce(KEY, frame["nonce"], self._upgrade_nonce)
            await self._out.put(encode_control("proof", **self._build(nonce), challenge="ef" * 32))

    async def recv(self):
        from tinyagentos.worker.link import LinkClosed
        if self._out.empty():
            raise LinkClosed(1006)
        return await self._out.get()

    async def close(self, code=1000):
        pass


@pytest.mark.asyncio
async def test_v_links_that_drop_right_after_the_proof_still_back_off(tmp_path):
    from tinyagentos.worker.link import LinkResponse, WorkerLink

    async def handler(req):
        return LinkResponse(200)

    delays: list = []
    link = WorkerLink("http://controller.test", "w1", KEY, tmp_path, handler=handler,
                      connect=_ProvesThenDrops(make_identity()[0]),
                      sleep=sleeper(delays, block_after=4), jitter=lambda: 0.0)
    task = asyncio.create_task(link.run())
    for _ in range(100):
        if len(delays) >= 5:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert delays[:5] == [1.0, 2.0, 4.0, 8.0, 16.0]


class _StuckBody:
    """An upstream body whose read and whose close both hang (a stuck socket)."""

    def __init__(self, started: asyncio.Event):
        self.started = started

    def __aiter__(self):
        return self

    async def __anext__(self):
        self.started.set()
        await asyncio.Event().wait()

    async def aclose(self):
        await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_w_a_stuck_upstream_close_never_stops_the_worker_reconnecting(tmp_path, monkeypatch):
    from tinyagentos.worker import link_streams
    from tinyagentos.worker.link import LinkResponse, WorkerLink
    monkeypatch.setattr(link_streams, "BODY_CLOSE_TIMEOUT_S", 0.05, raising=False)
    app, registry = make_controller(make_identity()[0], {"w1": KEY})
    started = asyncio.Event()

    async def handler(req):
        return LinkResponse(200, {}, _StuckBody(started))

    bridge = Bridge(app)
    link = WorkerLink("http://controller.test", "w1", KEY, tmp_path, handler=handler, connect=bridge,
                      sleep=sleeper([], block_after=3), jitter=lambda: 0.0)
    task = asyncio.create_task(link.run())
    first = await registry.wait_for("w1", 1.0)
    async with _client() as c:
        req = asyncio.create_task(c.get("taos-worker://w1/svc-x/stream"))
        await asyncio.wait_for(started.wait(), 1.0)
        await bridge.conns[0].sever()
        await asyncio.gather(req, return_exceptions=True)
    for _ in range(100):
        second = registry.get("w1")
        if second is not None and second is not first:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert second is not None and second is not first, "the worker never reconnected"


@pytest.mark.asyncio
async def test_x_upgrade_replayed_after_a_controller_restart_gets_no_link(tmp_path):
    """A captured upgrade replayed to a restarted controller (empty nonce cache)
    passes the HMAC check, but the controller's fresh challenge needs the
    pairing key to answer, so the replayer never gets a link."""
    from tinyagentos.cluster.link_frames import encode_control
    from tinyagentos.worker.link import LinkClosed, LinkResponse, WorkerLink
    build, _ = make_identity()
    app, registry = make_controller(build, {"w1": KEY})

    async def handler(req):
        return LinkResponse(200)

    bridge = Bridge(app)
    link = WorkerLink("http://controller.test", "w1", KEY, tmp_path, handler=handler, connect=bridge,
                      sleep=sleeper([], block_after=0), jitter=lambda: 0.0)
    task = asyncio.create_task(link.run())
    assert await registry.wait_for("w1", 1.0) is not None
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    captured = bridge.upgrades[0]

    app2, registry2 = make_controller(build, {"w1": KEY})  # the controller restarted
    raw = await Bridge(app2)("ws://controller.test/api/cluster/workers/w1/link", captured)
    await raw.send(encode_control("hello", nonce="ab" * 32))
    proof = json.loads(await asyncio.wait_for(raw.recv(), 1.0))
    assert proof["type"] == "proof"
    await raw.send(encode_control("ready", mac="00" * 32))  # no pairing key: cannot answer
    for _ in range(5):
        await asyncio.sleep(0.01)
    assert registry2.get("w1") is None, "a replayed upgrade got a working link"
    with pytest.raises(LinkClosed) as closed:
        await asyncio.wait_for(raw.recv(), 1.0)
    assert closed.value.code == 4005
