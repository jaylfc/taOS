"""The real command line against real TLS servers: the credential goes only to
the server that shows the pinned certificate."""
from __future__ import annotations

import json
import os
import signal
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tinyagentos.device_tls import load_or_create_device_tls_cert
from tinyagentos.session_collector.credential import write_credential

from .conftest import READY, app_line, hello

_ROOT = Path(__file__).resolve().parents[2]
_CREDENTIAL = "taoscol_sentinel-credential"


class Server:
    """Records what reaches it over HTTP. ``tls`` None: plain http."""

    def __init__(self, tls: Path | None, redirect: str | None = None):
        got = self.got = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                got.append((self.headers.get("authorization"), json.loads(body)))
                self.send_response(307 if redirect else 200)
                if redirect:
                    self.send_header("location", redirect)
                self.send_header("content-length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.handle_error = lambda *a: None
        self.pin = None
        if tls is not None:
            tls.mkdir(exist_ok=True)
            cert, key, self.pin = load_or_create_device_tls_cert(tls)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            self.http.socket = context.wrap_socket(
                self.http.socket, server_side=True, do_handshake_on_connect=False)
        scheme = "https" if tls else "http"
        self.url = f"{scheme}://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def world(tmp_path, fake_tuiui):
    servers, children = [], []
    log = tmp_path / "log"

    class World:
        tuiui = fake_tuiui

        def server(self, tls="a", **kw):
            made = Server(tmp_path / tls if tls else None, **kw)
            servers.append(made)
            return made

        def file(self, name, text):
            path = tmp_path / name
            path.write_text(text)
            os.chmod(path, 0o600)
            return path

        def start(self, *args, pin=None, port=None):
            text = "".join(f"{line}\n" for line in (_CREDENTIAL, pin, port) if line)
            credential = self.file("credential", text)
            with log.open("w") as out:
                children.append(subprocess.Popen(
                    [sys.executable, "-m", "tinyagentos.session_collector",
                     "--credential-file", str(credential), "--tuiui", str(fake_tuiui.path),
                     *args],
                    cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(_ROOT)},
                    stdout=out, stderr=out,
                ))
            return children[-1]

        def log(self):
            return log.read_text()

        def until(self, check, seconds=20.0):
            end = time.monotonic() + seconds
            n = 0
            while not check():
                assert time.monotonic() < end, self.log()
                # a change makes the collector send soon
                n += 1
                fake_tuiui.say(app_line(1, state="idle" if n % 2 else "working"))
                time.sleep(0.3)

    fake_tuiui.say(hello(), app_line(1), READY)
    yield World()
    for child in children:
        if child.poll() is None:
            child.send_signal(signal.SIGINT)  # so that it ends its tuiui child
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(5)
    for made in servers:
        made.http.shutdown()
        made.http.server_close()


def test_a_self_signed_controller_is_reached_through_its_pin(world):
    home = world.server()
    world.start("--controller", home.url, pin=home.pin)
    world.until(lambda: home.got)
    assert home.got[0][0] == f"Bearer {_CREDENTIAL}"
    assert _CREDENTIAL not in world.log()


def test_the_stored_tls_port_is_used_for_an_address_without_one(world):
    home = world.server()
    port = home.url.rsplit(":", 1)[1]
    world.start("--controller", "https://127.0.0.1", pin=home.pin, port=port)
    world.until(lambda: home.got)


def test_another_certificate_gets_nothing(world):
    home, foreign = world.server("a"), world.server("b")
    child = world.start("--controller", foreign.url, pin=home.pin)
    world.until(lambda: "pinned certificate" in world.log())
    assert foreign.got == [] and child.poll() is None


def test_a_changed_address_is_taken_only_with_the_pinned_certificate(world):
    home, foreign, moved = world.server("a"), world.server("b"), world.server("a")
    where = world.file("controller", home.url)
    world.start("--controller-file", str(where), pin=home.pin)
    world.until(lambda: home.got)
    where.write_text(foreign.url)
    seen = len(home.got)
    world.until(lambda: len(home.got) > seen + 2)  # still served by the last one
    assert foreign.got == []
    where.write_text(moved.url)
    world.until(lambda: moved.got)
    assert moved.got[0][1]["full"] is True
    assert foreign.got == []


def test_a_changed_address_cannot_lead_to_plain_http(world):
    home, plain = world.server(), world.server(None)
    where = world.file("controller", home.url)
    child = world.start("--controller-file", str(where), pin=home.pin)
    world.until(lambda: home.got)
    where.write_text(plain.url)
    seen = len(home.got)
    world.until(lambda: plain.got or len(home.got) > seen + 2)  # still served by the last one
    assert plain.got == [] and child.poll() is None


def test_an_address_file_needs_a_pin(world):
    where = world.file("controller", "https://taos.invalid")
    child = world.start("--controller-file", str(where))
    assert child.wait(20) != 0
    assert "fingerprint" in world.log()


def test_the_pinned_controller_cannot_redirect_the_credential(world):
    other = world.server("b")
    home = world.server("a", redirect=other.url)
    world.start("--controller", home.url, pin=home.pin)
    world.until(lambda: home.got)
    time.sleep(1.0)
    assert other.got == []


def test_without_a_pin_a_self_signed_controller_gets_nothing_and_says_why(world):
    home = world.server()
    child = world.start("--controller", home.url)
    world.until(lambda: "fingerprint" in world.log())
    assert home.got == [] and child.poll() is None


def test_it_waits_for_its_credential_and_takes_a_new_one(world):
    home = world.server()
    where = world.file("later", "x")
    where.unlink()
    child = world.start("--controller", home.url, "--credential-file", str(where))
    time.sleep(1.5)
    assert child.poll() is None and home.got == []
    first, second = _CREDENTIAL, _CREDENTIAL[:-4] + "zzzz"
    write_credential(where, first, home.pin)
    world.until(lambda: home.got)
    write_credential(where, second, home.pin)
    world.until(lambda: any(auth == f"Bearer {second}" for auth, _ in home.got), seconds=40)


def test_a_renewed_credential_keeps_the_watchers_and_the_last_address(world):
    home = world.server()
    address = world.file("address", home.url + "\n")
    where = world.file("later", "x")
    write_credential(where, _CREDENTIAL, home.pin)
    world.start("--controller-file", str(address), "--credential-file", str(where))
    world.until(lambda: home.got)
    address.unlink()
    second = _CREDENTIAL[:-4] + "zzzz"
    write_credential(where, second, home.pin)
    world.until(lambda: any(auth == f"Bearer {second}" for auth, _ in home.got), seconds=30)
    assert world.tuiui.starts() == 1
