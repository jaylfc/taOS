"""Cluster worker link (tsk-aytibe): one signed websocket from worker to controller.

In-process only: the controller is an ASGI app driven through the worker
link's ``connect`` seam in the same event loop (tests/helpers/worker_link_harness.py).
No real network, no sleep over 1 s, backoff and jitter injected.
"""
from __future__ import annotations

import asyncio
import logging
import os

import httpx
import pytest

from helpers.worker_link_harness import Bridge, make_controller, make_identity, sleeper

KEY = bytes(range(32))
OTHER_KEY = bytes(range(1, 33))
URL = "http://controller.test"


def _settings(**kw):
    from tinyagentos.cluster.link_frames import LinkSettings
    return LinkSettings(**kw)


def _client(**kw):
    from tinyagentos.cluster.worker_link_transport import make_http_client
    return make_http_client(timeout=httpx.Timeout(5.0, connect=kw.pop("connect", 1.0)), **kw)


async def _start(app, registry, handler, tmp_path, *, name="w1", key=KEY, sleep=None, bridge=None, wait=True):
    from tinyagentos.worker.link import WorkerLink
    bridge = bridge or Bridge(app)
    link = WorkerLink(URL, name, key, tmp_path / name, handler=handler, connect=bridge,
                      sleep=sleep or sleeper([], block_after=5), jitter=lambda: 0.0)
    task = asyncio.create_task(link.run())
    if wait:
        assert await registry.wait_for(name, 1.0) is not None, "link never came up"
    return link, task, bridge


async def _stop(*tasks):
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def _resp(status=200, headers=None, body=b""):
    from tinyagentos.worker.link import LinkResponse
    return LinkResponse(status=status, headers=headers or {}, body=body)


@pytest.fixture
def ctl():
    """Factory, so a missing product module fails the test rather than erroring its setup."""
    def make():
        build, fp = make_identity()
        app, registry = make_controller(build, {"w1": KEY, "w2": OTHER_KEY})
        return app, registry, fp
    return make


@pytest.mark.asyncio
async def test_a_get_and_post_reach_the_worker_handler(ctl, tmp_path):
    app, registry, _ = ctl()
    seen = []

    async def handler(req):
        seen.append((req.method, req.service, req.path, req.body))
        return _resp(201, {"x-from": "worker"}, b"hello " + req.body)

    _, task, _ = await _start(app, registry, handler, tmp_path)
    async with _client() as c:
        g = await c.get("taos-worker://w1/svc-x/path")
        p = await c.post("taos-worker://w1/svc-x/path", content=b"body")
    await _stop(task)
    assert (g.status_code, g.headers["x-from"], g.content) == (201, "worker", b"hello ")
    assert (p.status_code, p.content) == (201, b"hello body")
    assert seen == [("GET", "svc-x", "/path", b""), ("POST", "svc-x", "/path", b"body")]


@pytest.mark.asyncio
async def test_b_streamed_response_arrives_before_handler_finishes(ctl, tmp_path):
    app, registry, _ = ctl()
    release = asyncio.Event()

    async def body():
        yield b"one"
        await release.wait()
        yield b"two"

    async def handler(req):
        return _resp(200, {}, body())

    _, task, _ = await _start(app, registry, handler, tmp_path)
    async with _client() as c, c.stream("GET", "taos-worker://w1/svc-x/sse") as r:
        it = r.aiter_raw()
        first = await asyncio.wait_for(it.__anext__(), 1.0)
        release.set()
        rest = b"".join([chunk async for chunk in it])
    await _stop(task)
    assert (first, rest) == (b"one", b"two")


@pytest.mark.asyncio
async def test_c_three_concurrent_requests_complete_independently(ctl, tmp_path):
    app, registry, _ = ctl()
    gates = {n: asyncio.Event() for n in ("1", "2", "3")}

    async def handler(req):
        await gates[req.path.strip("/")].wait()
        return _resp(200, {}, req.path.encode())

    _, task, _ = await _start(app, registry, handler, tmp_path)
    async with _client() as c:
        reqs = [asyncio.create_task(c.get(f"taos-worker://w1/svc-x/{n}")) for n in ("1", "2", "3")]
        for n in ("3", "1", "2"):  # released out of order
            gates[n].set()
        out = await asyncio.wait_for(asyncio.gather(*reqs), 1.0)
    await _stop(task)
    assert [r.content for r in out] == [b"/1", b"/2", b"/3"]


@pytest.mark.asyncio
async def test_d_unsigned_or_wrongly_signed_upgrade_is_refused_401(ctl, tmp_path):
    from tinyagentos.worker.link import LinkRefused, signed_upgrade_headers
    app, registry, _ = ctl()
    bridge = Bridge(app)
    with pytest.raises(LinkRefused) as unsigned:
        await bridge("ws://controller.test/api/cluster/workers/w1/link", {})
    with pytest.raises(LinkRefused) as wrong:
        await bridge("ws://controller.test/api/cluster/workers/w1/link", signed_upgrade_headers(OTHER_KEY, "w1"))
    assert (unsigned.value.status, wrong.value.status) == (401, 401)
    assert registry.get("w1") is None


@pytest.mark.asyncio
async def test_e_worker_pinned_to_controller_a_refuses_controller_b(tmp_path, caplog):
    from tinyagentos.worker.link_pin import save_pin
    _, fp_a = make_identity()
    build_b, fp_b = make_identity()
    app, registry = make_controller(build_b, {"w1": KEY})
    save_pin(tmp_path / "w1", fp_a)
    called = []

    async def handler(req):
        called.append(req)
        return _resp()

    delays: list = []
    with caplog.at_level(logging.WARNING):
        _, task, bridge = await _start(app, registry, handler, tmp_path, sleep=sleeper(delays, block_after=1), wait=False)
        for _ in range(50):
            if delays:
                break
            await asyncio.sleep(0.01)
    await _stop(task)
    assert registry.get("w1") is None and not called
    assert bridge.conns and bridge.conns[0].closed_code is not None
    assert fp_a[:16] in caplog.text and fp_b[:16] in caplog.text


@pytest.mark.asyncio
async def test_f_no_live_link_raises_worker_unreachable_naming_the_worker(ctl):
    from tinyagentos.cluster.worker_link import WorkerUnreachable
    from tinyagentos.gpu_broker.adapters import EngineError
    ctl()
    async with _client(connect=0.2) as c:
        with pytest.raises(WorkerUnreachable) as exc:
            await asyncio.wait_for(c.get("taos-worker://ghost-worker/svc-x/ping"), 1.0)
    assert "ghost-worker" in str(exc.value) and isinstance(exc.value, EngineError)


@pytest.mark.asyncio
async def test_g_dropped_link_fails_in_flight_and_worker_reconnects_on_backoff(ctl, tmp_path):
    from tinyagentos.cluster.worker_link import WorkerUnreachable
    app, registry, _ = ctl()
    entered = asyncio.Event()

    async def handler(req):
        entered.set()
        await asyncio.Event().wait()

    delays: list = []
    _, task, bridge = await _start(app, registry, handler, tmp_path, sleep=sleeper(delays, block_after=3))
    first = registry.get("w1")
    async with _client() as c:
        req = asyncio.create_task(c.get("taos-worker://w1/svc-x/slow"))
        await asyncio.wait_for(entered.wait(), 1.0)
        await bridge.conns[0].sever()
        with pytest.raises(WorkerUnreachable):
            await asyncio.wait_for(req, 1.0)
    second = await registry.wait_for("w1", 1.0)
    await _stop(task)
    assert delays[:1] == [1.0]
    assert second is not None and second.conn_id > first.conn_id


@pytest.mark.asyncio
async def test_h_body_over_the_cap_answers_413(tmp_path):
    build, _ = make_identity()
    app, registry = make_controller(build, {"w1": KEY}, settings=_settings(body_cap=1024 * 1024))
    called = []

    async def handler(req):
        called.append(req)
        return _resp()

    _, task, _ = await _start(app, registry, handler, tmp_path)
    async with _client() as c:
        r = await c.post("taos-worker://w1/svc-x/upload", content=b"x" * (1024 * 1024 + 1))
    await _stop(task)
    assert r.status_code == 413 and not called


@pytest.mark.asyncio
async def test_i_3mib_response_travels_as_binary_frames_of_at_most_64kib(ctl, tmp_path):
    app, registry, _ = ctl()
    blob = os.urandom(3 * 1024 * 1024)

    async def handler(req):
        return _resp(200, {}, blob)

    _, task, bridge = await _start(app, registry, handler, tmp_path)
    async with _client() as c:
        r = await c.get("taos-worker://w1/svc-x/view")
    await _stop(task)
    sizes = [n for d, n in bridge.log if d == "w2c"]
    assert r.content == blob
    assert len(sizes) >= 48 and max(sizes) <= 64 * 1024


@pytest.mark.asyncio
async def test_j_caller_disconnect_cancels_the_worker_upstream_call(ctl, tmp_path):
    app, registry, _ = ctl()
    upstream_cancelled = asyncio.Event()

    async def body():
        yield b"first"
        try:
            await asyncio.Event().wait()
        finally:
            upstream_cancelled.set()

    async def handler(req):
        return _resp(200, {}, body())

    _, task, _ = await _start(app, registry, handler, tmp_path)
    async with _client() as c:
        async with c.stream("GET", "taos-worker://w1/svc-x/sse") as r:
            assert await asyncio.wait_for(r.aiter_raw().__anext__(), 1.0) == b"first"
        await asyncio.wait_for(upstream_cancelled.wait(), 1.0)
    await _stop(task)


@pytest.mark.asyncio
async def test_k_full_stream_queue_pauses_only_that_stream(tmp_path):
    build, _ = make_identity()
    app, registry = make_controller(build, {"w1": KEY}, settings=_settings(stream_queue=2))
    produced = []

    async def big():
        for i in range(40):
            produced.append(i)
            yield bytes([i]) * 1000

    async def handler(req):
        return _resp(200, {}, big() if req.path == "/big" else b"small")

    _, task, _ = await _start(app, registry, handler, tmp_path)
    async with _client() as c:
        async with c.stream("GET", "taos-worker://w1/svc-x/big") as slow:
            other = await asyncio.wait_for(c.get("taos-worker://w1/svc-x/small"), 1.0)
            await asyncio.sleep(0.05)
            paused_at = len(produced)
            data = b"".join([chunk async for chunk in slow.aiter_raw()])
    await _stop(task)
    assert other.content == b"small"
    assert paused_at <= 2 + 2, f"unread stream kept producing ({paused_at} chunks)"
    assert len(data) == 40 * 1000


@pytest.mark.asyncio
async def test_l_query_string_reaches_the_worker_unchanged(ctl, tmp_path):
    app, registry, _ = ctl()
    seen = []

    async def handler(req):
        seen.append(req.query)
        return _resp()

    _, task, _ = await _start(app, registry, handler, tmp_path)
    async with _client() as c:
        await c.get("taos-worker://w1/svc-x/view?filename=a%20b%26c.png&subfolder=&type=output")
    await _stop(task)
    assert seen == ["filename=a%20b%26c.png&subfolder=&type=output"]


@pytest.mark.asyncio
async def test_m_second_link_replaces_first_and_old_cleanup_keeps_new(ctl, tmp_path):
    app, registry, _ = ctl()

    async def handler(req):
        return _resp(200, {}, b"ok")

    _, t1, b1 = await _start(app, registry, handler, tmp_path, sleep=sleeper([], block_after=0))
    first = registry.get("w1")
    _, t2, _ = await _start(app, registry, handler, tmp_path / "second")
    for _ in range(50):
        if b1.conns[0].closed_code is not None and registry.get("w1") is not first:
            break
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)  # let the old link's cleanup run
    second = registry.get("w1")
    async with _client() as c:
        r = await c.get("taos-worker://w1/svc-x/after")
    await _stop(t1, t2)
    assert b1.conns[0].closed_code == 4001
    assert second is not None and second is not first and second.conn_id > first.conn_id
    assert r.content == b"ok"


@pytest.mark.asyncio
async def test_n_replayed_upgrade_and_cross_name_signature_are_refused(ctl, tmp_path):
    from tinyagentos.worker.link import LinkRefused, signed_upgrade_headers
    app, registry, _ = ctl()

    async def handler(req):
        return _resp()

    _, task, bridge = await _start(app, registry, handler, tmp_path)
    captured = bridge.upgrades[0]
    with pytest.raises(LinkRefused) as replay:
        await Bridge(app)("ws://controller.test/api/cluster/workers/w1/link", captured)
    with pytest.raises(LinkRefused) as cross:
        await Bridge(app)("ws://controller.test/api/cluster/workers/w2/link", signed_upgrade_headers(KEY, "w1"))
    await _stop(task)
    assert (replay.value.status, cross.value.status) == (401, 401)


@pytest.mark.asyncio
async def test_o_nothing_is_forwarded_before_the_in_session_proof(ctl, tmp_path):
    from tinyagentos.cluster.link_frames import encode_control
    from tinyagentos.cluster.worker_link import WorkerUnreachable
    from tinyagentos.worker.link import signed_upgrade_headers
    app, registry, _ = ctl()
    # Controller side: a worker that never answers the proof with ready gets no request.
    raw = await Bridge(app)("ws://controller.test/api/cluster/workers/w1/link", signed_upgrade_headers(KEY, "w1"))
    await raw.send(encode_control("hello", nonce="ab" * 32))
    assert '"proof"' in await asyncio.wait_for(raw.recv(), 1.0)
    async with _client(connect=0.2) as c:
        with pytest.raises(WorkerUnreachable):
            await c.get("taos-worker://w1/svc-x/early")
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(raw.recv(), 0.1)
    # Worker side: a controller whose proof fails never reaches the handler.
    bad_build, _ = make_identity()
    app2, registry2 = make_controller(lambda n: {**bad_build(n), "signature": "00" * 64}, {"w1": KEY})
    called = []

    async def handler(req):
        called.append(req)
        return _resp()

    delays: list = []
    _, task, bridge = await _start(app2, registry2, handler, tmp_path, sleep=sleeper(delays, block_after=1), wait=False)
    for _ in range(50):
        if delays:
            break
        await asyncio.sleep(0.01)
    await _stop(task)
    assert registry2.get("w1") is None and not called
    assert bridge.conns[0].closed_code == 4003


@pytest.mark.asyncio
async def test_p_strata_and_comfy_adapters_use_make_http_client(ctl, tmp_path):
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
    from tinyagentos.gpu_broker.registry import parse_engine_specs
    app, registry, _ = ctl()
    seen = []

    async def handler(req):
        seen.append((req.service, req.path, dict(req.headers).get("authorization")))
        if req.path == "/system_stats":
            return _resp(200, {"content-type": "application/json"}, b"{}")
        return _resp(200, {"content-type": "application/json"}, b'{"state": "ready"}')

    specs = parse_engine_specs({"gpu_engines": [
        {"name": "strata", "kind": "strata-ctl", "url": "taos-worker://w1/svc-strata", "worker": "w1"},
        {"name": "comfy", "kind": "comfyui", "url": "taos-worker://w1/svc-comfy", "worker": "w1"},
    ]})
    _, task, _ = await _start(app, registry, handler, tmp_path)
    strata = await StrataCtlAdapter(specs[0], "tok").status()
    comfy = await ComfyUIAdapter(specs[1]).status()
    await _stop(task)
    assert strata == {"state": "ready"} and comfy == {"state": "ready"}
    assert seen == [("svc-strata", "/engine/status", "Bearer tok"), ("svc-comfy", "/system_stats", None)]


@pytest.mark.asyncio
async def test_q_unpinned_worker_pins_on_first_verified_link_once(ctl, tmp_path, caplog):
    from tinyagentos.worker.link_pin import load_pin, pin_path
    app, registry, fp = ctl()

    async def handler(req):
        return _resp()

    with caplog.at_level(logging.INFO):
        _, task, _ = await _start(app, registry, handler, tmp_path)
    await _stop(task)
    assert load_pin(tmp_path / "w1") == fp
    assert (pin_path(tmp_path / "w1").stat().st_mode & 0o777) == 0o600
    assert caplog.text.count("pinned controller fingerprint") == 1


@pytest.mark.asyncio
async def test_r_real_app_route_registry_and_worker_list_link_state(client, app, tmp_path, worker_request_signer):
    import hashlib
    import json
    from tinyagentos.cluster.worker_link import get_registry
    registry = app.state.worker_links
    assert get_registry() is registry
    if app.state.cluster_pairing._db is None:  # noqa: SLF001
        await app.state.cluster_pairing.init()
    code = "link-test-code"
    for path, body in (
        ("/api/cluster/pairing/announce", {"name": "w9", "url": "http://w9.test:1", "platform": "linux",
                                           "code_hash": hashlib.sha256(code.encode()).hexdigest()}),
        ("/api/cluster/pairing/confirm", {"name": "w9", "code": code}),
    ):
        assert (await client.post(path, json=body)).status_code == 200
    claim = await client.post("/api/cluster/pairing/claim", json={"name": "w9", "code": code})
    key = bytes.fromhex(claim.json()["signing_key"])
    reg = json.dumps({"name": "w9", "url": "http://w9.test:1", "platform": "linux", "hardware": {},
                      "backends": [], "capabilities": [], "models": []}).encode()
    hdrs = worker_request_signer(key, "w9", "POST", "/api/cluster/workers", reg)
    assert (await client.post("/api/cluster/workers", content=reg,
                              headers={**hdrs, "content-type": "application/json"})).status_code == 200

    async def handler(req):
        return _resp(200, {}, b"via real app")

    _, task, _ = await _start(app, registry, handler, tmp_path, name="w9", key=key)
    async with _client() as c:
        r = await c.get("taos-worker://w9/svc-x/ping")
    rows = (await client.get("/api/cluster/workers")).json()
    await _stop(task)
    assert r.content == b"via real app"
    row = next(w for w in rows if w["name"] == "w9")
    assert row["link"]["state"] == "up" and row["link"]["since"]


@pytest.mark.asyncio
async def test_s_misbehaving_worker_cannot_grow_controller_queues(tmp_path):
    import json
    from tinyagentos.cluster.link_frames import encode_control, encode_data
    from tinyagentos.cluster.worker_link import WorkerUnreachable
    from tinyagentos.worker.link import signed_upgrade_headers
    build, _ = make_identity()
    app, registry = make_controller(build, {"w1": KEY}, settings=_settings(stream_queue=2))
    raw = await Bridge(app)("ws://controller.test/api/cluster/workers/w1/link", signed_upgrade_headers(KEY, "w1"))
    await raw.send(encode_control("hello", nonce="cd" * 32))
    await raw.recv()
    await raw.send(encode_control("ready"))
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
