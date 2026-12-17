"""comfy-ctl: run the real script as a subprocess against a fake ComfyUI server command."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "tinyagentos" / "engine_ctl" / "comfy_ctl.py"
TOKEN = "tok-comfy-test"

FAKE = """
import http.server, signal, sys
if '--ignore-term' in sys.argv:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == '/system_stats' else 404); self.end_headers(); self.wfile.write(b'{}')
    def log_message(self, *a): pass
http.server.HTTPServer(('127.0.0.1', int(sys.argv[1])), H).serve_forever()
"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _req(port, method, path, body=None, token=TOKEN):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _up(extra_fake="", tmp_path=None, mode=0o600):
    tok = tmp_path / "ctl.token"
    tok.write_text(TOKEN + "\n")
    tok.chmod(mode)
    fake = tmp_path / "fake_comfy.py"
    fake.write_text(FAKE)
    cport, lport = _port(), _port()
    cmd = f"{sys.executable} {fake} {{port}} {extra_fake}"
    p = subprocess.Popen([sys.executable, str(SCRIPT), "--server-cmd", cmd, "--comfy-port", str(cport),
                          "--listen-port", str(lport), "--token-file", str(tok)],
                         stderr=subprocess.PIPE, start_new_session=True)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", lport), timeout=0.2).close()
            return p, lport, cport
        except OSError:
            if p.poll() is not None:
                break
            time.sleep(0.05)
    raise AssertionError(f"comfy-ctl did not start: {p.stderr.read().decode()}")


@pytest.fixture
def ctl(tmp_path):
    procs = []

    def make(extra_fake=""):
        p, lport, cport = _up(extra_fake, tmp_path)
        procs.append(p)
        return lport, cport

    yield make
    for p in procs:
        p.terminate()
        p.wait(timeout=20)


def _wait_ready(port):
    for _ in range(100):
        if _req(port, "GET", "/engine/ready")[0] == 200:
            return
        time.sleep(0.1)
    raise AssertionError("never ready")


def _alive(cport) -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{cport}/system_stats", timeout=1).close()
        return True
    except OSError:
        return False


def test_no_endpoint_answers_without_the_token(ctl):
    port, _ = ctl()
    for method, path in [("GET", "/engine/status"), ("GET", "/engine/ready"),
                         ("POST", "/engine/load"), ("POST", "/engine/unload")]:
        for tok in (None, "wrong"):
            assert _req(port, method, path, {} if method == "POST" else None, token=tok)[0] == 401


def test_load_ready_unload_lifecycle(ctl):
    port, cport = ctl()
    assert _req(port, "GET", "/engine/status")[1]["state"] == "unloaded"
    assert _req(port, "GET", "/engine/ready")[0] == 503
    code, body = _req(port, "POST", "/engine/load", {"holder": "job1"})
    assert code == 202 and body["state"] == "loading"
    _wait_ready(port)
    assert _alive(cport)
    st = _req(port, "GET", "/engine/status")[1]
    assert st["state"] == "ready" and st["holder"] == "job1"
    code, body = _req(port, "POST", "/engine/unload", {"holder": "job1", "wait_s": 5})
    assert code == 200 and body["state"] == "unloaded" and body["killed"] is False
    assert not _alive(cport)
    assert _req(port, "GET", "/engine/ready")[0] == 503


def test_other_holder_is_refused_and_no_holder_overrides(ctl):
    port, cport = ctl()
    _req(port, "POST", "/engine/load", {"holder": "job1"})
    assert _req(port, "POST", "/engine/unload", {"holder": "job2"})[0] == 409
    assert _req(port, "POST", "/engine/load", {"holder": "job2"})[0] == 409
    assert _req(port, "POST", "/engine/unload", {"wait_s": 5})[0] == 200


def test_sigkill_after_wait_when_server_ignores_sigterm(ctl):
    port, cport = ctl("--ignore-term")
    _req(port, "POST", "/engine/load", {"holder": "j"})
    _wait_ready(port)
    t0 = time.monotonic()
    code, body = _req(port, "POST", "/engine/unload", {"holder": "j", "wait_s": 1})
    assert code == 200 and body["killed"] is True and time.monotonic() - t0 < 10
    assert not _alive(cport)


def test_crashed_server_reports_failed(ctl, tmp_path):
    port, cport = ctl()
    _req(port, "POST", "/engine/load", {"holder": "j"})
    _wait_ready(port)
    pid = _req(port, "GET", "/engine/status")[1]["pid"]
    os.killpg(os.getpgid(pid), 9)
    time.sleep(0.3)
    st = _req(port, "GET", "/engine/status")[1]
    assert st["state"] == "failed" and "exited" in st["last_error"]
    assert _req(port, "GET", "/engine/ready")[0] == 503


def test_unreadable_token_modes_refuse_to_start(tmp_path):
    with pytest.raises(AssertionError, match="did not start"):
        _up(tmp_path=tmp_path, mode=0o644)
