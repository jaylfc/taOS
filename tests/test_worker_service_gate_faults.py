"""Faults in the worker service gate (tsk-faqzo7). One test per point."""
from __future__ import annotations

import asyncio
import gzip
import inspect
import json
import logging
import os
import socket
import socketserver
import stat
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from tinyagentos.worker.link_pin import save_pin
from tinyagentos.worker.service_gate import GateRequest, ServiceGate, build_service_handler
from tinyagentos.worker.service_manifest import ManifestError, ServiceLocal, ServiceManifest, load_manifests

def _req(method, service, path, body=b"", timeout_s=None):
    return GateRequest(1, method, service, path, headers=[], body=body, timeout_s=timeout_s)

def _link(method, service, path):
    return SimpleNamespace(stream=1, method=method, service=service, path=path, query="", headers=[], body=b"", timeout_s=None)

def _base(**over):
    raw = {"id": "svc-a", "label": "A", "kind": "comfyui", "capabilities": ["image"], "cards": ["card0"],
           "local": {"url": "http://127.0.0.1:9"}}
    raw.update(over)
    return raw

def _ctl(local, token: Path, hold=60):
    return {"local": local, "token_file": str(token), "hold_grace_s": hold}

def _token(tmp_path: Path, name="tok") -> Path:
    path = tmp_path / name
    path.write_text("secret-token", encoding="utf-8")
    os.chmod(path, 0o600)
    return path

def _write_manifest(directory: Path, name: str, raw: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    path = directory / name
    path.write_text(json.dumps(raw), encoding="utf-8")
    os.chmod(path, 0o600)

def _gate(manifests, **kw):
    kw.setdefault("worker_name", "w1")
    kw.setdefault("controller_fingerprint", "fp1")
    return ServiceGate(manifests, **kw)

class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _serve(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        self.server.hits.append((self.command, self.path.split("?")[0], body))
        code, payload, extra = self.server.reply
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        for key, value in extra:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _serve

def _serve(reply, path: Path | None = None):
    if path is None:
        srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Handler)
    else:
        if path.exists():
            path.unlink()
        srv = socketserver.ThreadingUnixStreamServer(str(path), _Handler)
    srv.hits, srv.reply = [], reply
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _stop(srv):
    srv.shutdown()
    srv.server_close()


def _pairs(headers):
    items = headers.items() if isinstance(headers, dict) else headers
    return [(str(k).lower(), str(v)) for k, v in items]


def _manifest(raw):
    return ServiceManifest.from_dict(raw)


@pytest.mark.asyncio
async def test_point1_engine_paths_use_ctl_address(tmp_path):
    plain = (200, b'{"ok":true}', [("Content-Type", "application/json")])
    engine = _serve(plain)
    sock = tmp_path / "ctl.sock"
    ctl = _serve((200, {"state": "unloaded", "holder": None}, [("Content-Type", "application/json")]), sock)
    try:
        token = _token(tmp_path)
        port = engine.server_address[1]
        raw = _base(id="svc-comfy1", local={"url": f"http://127.0.0.1:{port}"}, ctl=_ctl(str(sock), token))
        gate = _gate([_manifest(raw)])
        status = await gate.handle(_req("GET", "svc-comfy1", "/engine/status"))
        assert status.status == 200
        assert any(path == "/engine/status" for _, path, _ in ctl.hits)
        assert not any(path == "/engine/status" for _, path, _ in engine.hits)
        prompt = await gate.handle(_req("POST", "svc-comfy1", "/prompt", b"{}"))
        assert prompt.status == 200
        assert any(path == "/prompt" for _, path, _ in engine.hits)
        assert not any(path == "/prompt" for _, path, _ in ctl.hits)
        bare = _manifest(_base(id="svc-noc1", local={"url": f"http://127.0.0.1:{port}"}))
        refused = await _gate([bare]).handle(_req("GET", "svc-noc1", "/engine/status"))
        assert refused.status == 403
        with pytest.raises(ManifestError):
            _manifest(_base(id="svc-bad1", ctl=_ctl("http://127.0.0.1.example.com:9", token)))
    finally:
        _stop(engine)
        _stop(ctl)


@pytest.mark.asyncio
async def test_point2_kind_table_holds_engine_ctl_and_safe_action(tmp_path):
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        return httpx.Response(200, json={"ok": True})

    token = _token(tmp_path)
    gate = _gate([
        _manifest(_base(id="svc-comfy1", local={"url": "http://127.0.0.1:18188"}, ctl=_ctl("http://127.0.0.1:18189", token))),
        _manifest(_base(id="svc-strata1", kind="strata-ctl", local={"url": "http://127.0.0.1:18190"},
                        ctl=_ctl("http://127.0.0.1:18190", token))),
        _manifest(_base(id="svc-chat1", kind="openai-compatible", local={"url": "http://127.0.0.1:18191"})),
        _manifest(_base(id="svc-other1", kind="custom-engine", local={"url": "http://127.0.0.1:18192"})),
    ], transport=httpx.MockTransport(handler))
    assert (await gate.handle(_req("POST", "svc-comfy1", "/engine/load", b'{"holder":"job1"}'))).status == 200
    assert ("POST", "/engine/load") in seen
    assert (await gate.handle(_req("GET", "svc-strata1", "/engine/status"))).status == 200
    assert (await gate.handle(_req("POST", "svc-strata1", "/prompt", b"{}"))).status == 403
    assert (await gate.handle(_req("GET", "svc-chat1", "/v1/models"))).status == 200
    assert (await gate.handle(_req("POST", "svc-chat1", "/v1/chat/completions", b"{}"))).status == 200
    assert (await gate.handle(_req("GET", "svc-chat1", "/v1/chat/completions"))).status == 403
    assert (await gate.handle(_req("GET", "svc-other1", "/v1/models"))).status == 403


@pytest.mark.asyncio
async def test_point3_manifest_allowlist_only_narrows():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    wide = _manifest(_base(allowlist=[{"method": "POST", "path": "/admin"}, {"method": "POST", "path": "/prompt"}]))
    gate = _gate([wide], transport=transport)
    assert (await gate.handle(_req("POST", "svc-a", "/admin", b"{}"))).status == 403
    assert (await gate.handle(_req("POST", "svc-a", "/prompt", b"{}"))).status == 200
    narrow = _manifest(_base(id="svc-b", allowlist=[{"method": "POST", "path": "/prompt"}]))
    assert (await _gate([narrow], transport=transport).handle(_req("GET", "svc-b", "/history"))).status == 403
    empty = _manifest(_base(id="svc-c", allowlist=[]))
    assert (await _gate([empty], transport=transport).handle(_req("POST", "svc-c", "/prompt", b"{}"))).status == 403
    for bad in (["POST /prompt"], [{"method": "POST"}], [{"method": "POST", "path": "/prompt", "extra": "x"}],
                [{"method": 1, "path": "/prompt"}]):
        with pytest.raises(ManifestError):
            _manifest(_base(id="svc-bad3", allowlist=bad))


def test_point4_loopback_url_is_parsed():
    for url in ("http://127.0.0.1:18188", "http://localhost:1", "http://[::1]:1", "http://127.0.0.1:1/"):
        assert ServiceLocal.from_dict({"url": url}).url == url
    bad = ("http://127.0.0.1.example.com:9", "http://127.0.0.1@example.com:9", "http://user:pw@127.0.0.1:9",
           "http://127.0.0.1", "http://127.0.0.1:9/extra", "https://127.0.0.1:9", "http://8.8.8.8:9",
           "http://127.0.0.1:9/extra?q=1")
    for url in bad:
        with pytest.raises(ManifestError):
            ServiceLocal.from_dict({"url": url})


@pytest.mark.asyncio
async def test_point5_pin_is_read_when_the_request_arrives(tmp_path):
    assert "state_dir" in inspect.signature(ServiceGate.__init__).parameters
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.content)
        return httpx.Response(202, json={"state": "loading"})

    token = _token(tmp_path)
    raw = _base(id="svc-ctl1", kind="comfy-ctl", local={"url": "http://127.0.0.1:18189"},
                ctl=_ctl("http://127.0.0.1:18189", token))
    gate = _gate([_manifest(raw)], controller_fingerprint="unknown", state_dir=tmp_path,
                 transport=httpx.MockTransport(handler))
    missing = await gate.handle(_req("POST", "svc-ctl1", "/engine/load", b'{"holder":"job1"}'))
    assert missing.status == 409 and seen == [] and b"unknown" not in missing.body
    pin = "ab" * 32
    save_pin(tmp_path, pin)
    ok = await gate.handle(_req("POST", "svc-ctl1", "/engine/load", b'{"holder":"job1"}'))
    sent = json.loads(seen[-1])
    assert ok.status == 202 and sent["holder"].startswith(pin[:16] + ":") and sent["holder"].endswith("job1")
    assert "unknown" not in sent["holder"]
    (tmp_path / "controller_fingerprint").write_text("not-a-pin", encoding="ascii")
    bad = await gate.handle(_req("POST", "svc-ctl1", "/engine/renew", b'{"holder":"job1"}'))
    assert bad.status == 409 and b"unknown" not in bad.body


@pytest.mark.asyncio
async def test_point6_holder_is_an_object_noted_after_success(tmp_path):
    prefix = "ab" * 8
    status_n = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/engine/status":
            status_n["n"] += 1
            holder = prefix + ":job9" if status_n["n"] == 1 else "zzzzzzzzzzzzzzzz:other"
            return httpx.Response(200, json={"holder": holder, "state": "ready"})
        if request.url.path == "/engine/load" and b"fail" in request.content:
            return httpx.Response(500, json={"error": "no"})
        if request.url.path == "/engine/load":
            return httpx.Response(202, json={"state": "loading"})
        return httpx.Response(200, json={"state": "unloaded"})

    token = _token(tmp_path)
    gate = _gate([
        _manifest(_base(id="svc-ctl1", kind="comfy-ctl", local={"url": "http://127.0.0.1:18189"},
                        ctl=_ctl("http://127.0.0.1:18189", token))),
        _manifest(_base(id="svc-comfy1", local={"url": "http://127.0.0.1:18188"}, ctl=_ctl("http://127.0.0.1:18190", token))),
        _manifest(_base(id="svc-strata1", kind="strata-ctl", local={"url": "http://127.0.0.1:18191"},
                        ctl=_ctl("http://127.0.0.1:18191", token))),
    ], controller_fingerprint=prefix, transport=httpx.MockTransport(handler))
    assert json.loads((await gate.handle(_req("GET", "svc-ctl1", "/engine/status"))).body)["holder"] == "job9"
    assert json.loads((await gate.handle(_req("GET", "svc-ctl1", "/engine/status"))).body)["holder"] == "zzzzzzzzzzzzzzzz:other"
    assert (await gate.handle(_req("POST", "svc-ctl1", "/engine/load", json.dumps({"holder": "j" * 201}).encode()))).status == 400
    for body in (b"[1]", b'"x"', b"1", b"null"):
        try:
            got = await gate.handle(_req("POST", "svc-ctl1", "/engine/unload", body))
        except Exception as exc:  # noqa: BLE001
            pytest.fail(f"non-object JSON raised {type(exc).__name__}")
        assert got.status == 400
    assert (await gate.handle(_req("POST", "svc-comfy1", "/engine/load", b'{"holder":"fail-job"}'))).status == 500
    assert "svc-comfy1" not in gate._last_holder
    assert (await gate.handle(_req("POST", "svc-comfy1", "/engine/load", b'{"holder":"job1"}'))).status == 202
    assert gate._last_holder.get("svc-comfy1", "").endswith("job1")
    assert (await gate.handle(_req("POST", "svc-comfy1", "/engine/unload", b'{"holder":"job1"}'))).status == 200
    assert "svc-comfy1" not in gate._last_holder
    assert (await gate.handle(_req("POST", "svc-strata1", "/engine/load", b'{"holder":"job2"}'))).status == 202
    assert "svc-strata1" not in gate._last_holder


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class _Sleep:
    def __init__(self, clock: _Clock):
        self.clock, self.auto, self.parked = clock, True, False
        self.release = asyncio.Event()

    async def __call__(self, delay):
        if not self.auto:
            self.parked = True
            await self.release.wait()
            return
        self.clock.now += delay
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_point7_deadman_is_one_task_per_service_grace(tmp_path):
    params = inspect.signature(ServiceGate.__init__).parameters
    assert "clock" in params and "sleep" in params
    clock, sleep, calls = _Clock(), None, []
    sleep = _Sleep(clock)

    async def handler(request: httpx.Request) -> httpx.Response:
        port, path = request.url.port, request.url.path
        calls.append((clock.now, port, path))
        if path == "/engine/load" and port != 18004:
            return httpx.Response(202, json={"state": "loading"})
        if path == "/engine/status":
            return httpx.Response(200, json={"holder": "fp1:job", "op": "ready"})
        if port == 18002:
            if not any(item[1] == 18002 and item[2] == "/engine/unload" for item in calls[:-1]):
                raise RuntimeError("ctl exploded")
            return httpx.Response(200, json={"state": "unloaded"})
        if port == 18003:
            prior = [item for item in calls if item[1] == 18003 and item[2] == "/engine/unload"]
            if len(prior) == 1:
                return httpx.Response(409, json={"op": "loading"})
            return httpx.Response(200, json={"state": "unloaded"})
        if port == 18004:
            return httpx.Response(200, json={"state": "loaded"})
        prior = [item for item in calls if item[1] == 18001 and item[2] == "/engine/unload"]
        if len(prior) <= 6:
            return httpx.Response(500, json={"error": "no"})
        return httpx.Response(200, json={"state": "unloaded"})

    token = _token(tmp_path)

    def manifest(sid, kind, port, hold, top=None):
        raw = _base(id=sid, kind=kind, local={"url": f"http://127.0.0.1:{port}"},
                    ctl=_ctl(f"http://127.0.0.1:{port}", token, hold))
        if top is not None:
            raw["hold_grace_s"] = top
        return _manifest(raw)

    gate = _gate([
        manifest("svc-b", "comfyui", 18002, 30),
        manifest("svc-d", "strata-ctl", 18004, 30),
        manifest("svc-a", "comfyui", 18001, 30, top=9999),
        manifest("svc-c", "comfyui", 18003, 50),
    ], transport=httpx.MockTransport(handler), clock=clock, sleep=sleep)
    for sid in ("svc-b", "svc-a", "svc-c"):
        assert (await gate.handle(_req("POST", sid, "/engine/load", b'{"holder":"job1"}'))).status == 202
    mark = len(calls)
    await gate.on_link_down()
    await asyncio.wait_for(gate._deadman_task, timeout=2)
    dead = calls[mark:]
    a = [t for t, port, path in dead if port == 18001 and path == "/engine/unload"]
    b = [t for t, port, path in dead if port == 18002 and path == "/engine/unload"]
    c = [t for t, port, path in dead if port == 18003 and path == "/engine/unload"]
    d = [path for _, port, path in dead if port == 18004]
    assert a[0] == 30
    assert [round(a[i + 1] - a[i], 6) for i in range(len(a) - 1)] == [5, 10, 20, 40, 60, 60]
    assert b == [30, 35]
    assert c == [50, 55]
    assert "/engine/load" in d and "/engine/unload" not in d
    sleep.auto = False
    await gate.on_link_up()
    await gate.on_link_down()
    for _ in range(20):
        await asyncio.sleep(0)
        if sleep.parked:
            break
    task, down_at = gate._deadman_task, gate._down_at
    await gate.on_link_down()
    assert gate._down_at == down_at and gate._deadman_task is task
    await gate.on_link_up()
    await asyncio.sleep(0)
    assert task.cancelled()
    gate.stop()
    await gate.on_link_down()
    assert gate._down_at is None
    assert "_service_gate.stop()" in Path("tinyagentos/worker/agent.py").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_point8_compressed_body_and_repeated_headers(tmp_path):
    payload = b'{"ok":true}'
    extra = [("Content-Encoding", "gzip"), ("Content-Type", "application/json"), ("X-Dup", "one"), ("X-Dup", "two")]
    engine = _serve((200, gzip.compress(payload), extra))
    sock = tmp_path / "eng.sock"
    unix = _serve((200, gzip.compress(payload), extra), sock)
    try:
        gate = _gate([
            _manifest(_base(id="svc-tcp1", local={"url": f"http://127.0.0.1:{engine.server_address[1]}"})),
            _manifest(_base(id="svc-uds1", local={"uds": str(sock)})),
        ])
        handler = build_service_handler(gate)
        for sid in ("svc-tcp1", "svc-uds1"):
            resp = await handler(_link("GET", sid, "/history"))
            pairs = _pairs(resp.headers)
            assert ("content-encoding", "gzip") not in pairs
            assert ("x-dup", "one") in pairs and ("x-dup", "two") in pairs
            assert resp.body == payload
    finally:
        _stop(engine)
        _stop(unix)


@pytest.mark.asyncio
async def test_point9_forward_errors_become_status_codes(tmp_path):
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    closed = probe.getsockname()[1]
    probe.close()
    missing_uds = tmp_path / "missing.sock"
    token = _token(tmp_path, "UNIQTOKEN")
    gone = tmp_path / "no-such-UNIQTOKEN"
    release = asyncio.Event()

    async def hang(_reader, writer):
        try:
            await release.wait()
        finally:
            writer.close()

    tcp_hang = await asyncio.start_server(hang, "127.0.0.1", 0)
    tcp_port = tcp_hang.sockets[0].getsockname()[1]
    unix_path = tmp_path / "hang.sock"
    unix_hang = await asyncio.start_unix_server(hang, path=str(unix_path))
    try:
        gate = _gate([
            _manifest(_base(id="svc-down1", local={"url": f"http://127.0.0.1:{closed}"})),
            _manifest(_base(id="svc-down2", local={"uds": str(missing_uds)})),
            _manifest(_base(id="svc-slow1", local={"url": f"http://127.0.0.1:{tcp_port}"})),
            _manifest(_base(id="svc-slow2", local={"uds": str(unix_path)})),
            _manifest(_base(id="svc-tok1", kind="comfy-ctl", local={"url": "http://127.0.0.1:9"},
                            ctl=_ctl("http://127.0.0.1:9", gone))),
        ])
        refused = await gate.handle(_req("GET", "svc-down1", "/history"))
        refused_uds = await gate.handle(_req("GET", "svc-down2", "/history"))
        timed = await gate.handle(_req("GET", "svc-slow1", "/history", timeout_s=0.2))
        timed_uds = await gate.handle(_req("GET", "svc-slow2", "/history", timeout_s=0.2))
        token_resp = await gate.handle(_req("POST", "svc-tok1", "/engine/load", b'{"holder":"job1"}'))
        assert (refused.status, refused_uds.status, timed.status, timed_uds.status, token_resp.status) == (502, 502, 504, 504, 503)
        blob = b" ".join(item.body for item in (refused, refused_uds, timed, timed_uds, token_resp))
        for secret in (str(closed), "127.0.0.1", str(missing_uds), str(unix_path), "UNIQTOKEN", str(token)):
            assert secret.encode() not in blob
        assert len(refused.body) < 120 and len(timed.body) < 120 and len(token_resp.body) < 120
    finally:
        release.set()
        tcp_hang.close()
        unix_hang.close()
        await tcp_hang.wait_closed()
        await unix_hang.wait_closed()


def test_point10_proxy_device_makes_the_directory_only(tmp_path):
    from tinyagentos.worker import service_proxy

    assert hasattr(service_proxy, "proxy_device_settings")
    base = tmp_path / "proxies"
    settings = service_proxy.proxy_device_settings(
        base, service_id="svc-1", uid=os.getuid(), gid=os.getgid(), connect="tcp:127.0.0.1:8188")
    sock = base / "svc-1.sock"
    assert stat.S_IMODE(os.stat(base).st_mode) == 0o700 and not sock.exists()
    assert settings["listen"] == f"unix:{sock}" and settings["connect"] == "tcp:127.0.0.1:8188"
    assert settings["bind"] == "host" and str(settings["mode"]) == "0600"
    assert str(settings["uid"]) == str(os.getuid()) and str(settings["gid"]) == str(os.getgid())


def test_point11_service_id_and_duplicate_files(tmp_path, caplog):
    assert _manifest(_base(id="svc-" + ("a" * 60))).id.endswith("a")
    for bad in ("svc-", "svc-Foo", "svc-a_b", "svc-a.b", "svc-" + ("a" * 61), "svc-a/b"):
        with pytest.raises(ManifestError):
            _manifest(_base(id=bad))
    directory = tmp_path / "services"
    _write_manifest(directory, "b.json", _base(id="svc-dup1", label="second"))
    _write_manifest(directory, "a.json", _base(id="svc-dup1", label="first"))
    _write_manifest(directory, "c.json", _base(id="svc-Foo", label="nope"))
    with caplog.at_level(logging.WARNING, logger="tinyagentos.worker.service_manifest"):
        loaded = load_manifests(directory)
    assert [item.label for item in loaded] == ["first"]
    assert any("svc-dup1" in rec.message for rec in caplog.records)


@pytest.mark.asyncio
async def test_point12_heartbeat_reloads_without_disturbing_a_request(tmp_path):
    assert "services_dir" in inspect.signature(ServiceGate.__init__).parameters
    directory = tmp_path / "services"
    entered, release = asyncio.Event(), asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.port == 1111:
            entered.set()
            await release.wait()
        return httpx.Response(200, json={"port": request.url.port})

    _write_manifest(directory, "a.json", _base(id="svc-one", label="One", local={"url": "http://127.0.0.1:1111"}))
    gate = _gate([], services_dir=directory, transport=httpx.MockTransport(handler))
    assert [row["id"] for row in gate.heartbeat_services()] == ["svc-one"]
    _write_manifest(directory, "b.json", _base(id="svc-two", label="Two", local={"url": "http://127.0.0.1:2222"}))
    assert (await gate.handle(_req("POST", "svc-two", "/prompt", b"{}"))).status == 404
    assert {row["id"] for row in gate.heartbeat_services()} == {"svc-one", "svc-two"}
    task = asyncio.create_task(gate.handle(_req("POST", "svc-one", "/prompt", b"{}")))
    await entered.wait()
    _write_manifest(directory, "a.json", _base(id="svc-one", label="Renamed", local={"url": "http://127.0.0.1:3333"}))
    rows = gate.heartbeat_services()
    assert next(row for row in rows if row["id"] == "svc-one")["label"] == "Renamed"
    release.set()
    assert json.loads((await task).body)["port"] == 1111
    assert json.loads((await gate.handle(_req("POST", "svc-one", "/prompt", b"{}"))).body)["port"] == 3333
    for name in ("a.json", "b.json"):
        (directory / name).unlink()
    assert gate.heartbeat_services() == []
    broken = tmp_path / "not-a-directory"
    broken.write_text("x", encoding="utf-8")
    assert _gate([], services_dir=broken).heartbeat_services() == []


def test_point13_link_does_not_guard_gate_methods():
    text = Path("tinyagentos/worker/link.py").read_text(encoding="utf-8")
    assert "hasattr" not in text and "sweep_deadman" not in text and "_manifests" not in text
