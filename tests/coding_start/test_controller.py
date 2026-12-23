"""How the program at a place reaches its controller and knows its orders: a real
TLS server, real certificates and openssl. And the single file it is shipped as."""
from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import json
import os
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tinyagentos.coding_start import controller
from tinyagentos.coding_start.controller import Line, NoAnswer, NotUsable, post, read_address, signed_by_hub

ROOT = Path(__file__).resolve().parents[2]
GOOD = ["taosplc_" + "a" * 43, "AB:" * 31 + "AB", "6974", "ac-6n7os4", "u-1"]


@pytest.fixture
def server(tmp_path):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
                    "-subj", "/CN=x", "-keyout", tmp_path / "k", "-out", tmp_path / "c"], check=True, capture_output=True)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            web.length = int(self.headers["Content-Length"])
            body = self.rfile.read(web.length)
            web.got.append((self.path, self.headers["Authorization"], json.loads(body)))
            status, raw = web.says
            self.send_response(status)
            self.send_header("Location", "https://elsewhere/")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_):
            pass

    web = HTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / "c", tmp_path / "k")
    web.socket = context.wrap_socket(web.socket, server_side=True)
    web.got, web.says = [], (200, b'{"a": 1}')
    web.pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert((tmp_path / "c").read_text())).hexdigest()
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield web
    web.shutdown()
    web.server_close()


def ask(server, pin=None, timeout=5.0):
    line = Line(GOOD[0], pin or server.pin, server.server_port, "p", "u")
    return post(line, ("127.0.0.1", server.server_port), "/x", {"running": []}, timeout)


def test_a_request(server):
    assert ask(server) == (200, {"a": 1})
    assert server.got == [("/x", f"Bearer {GOOD[0]}", {"running": []})]


def test_long_names_fit(server):
    """200 of them have to stay below what the route takes."""
    body = {"folders": ["ü" * 127] * 200}
    line = Line(GOOD[0], server.pin, server.server_port, "p", "u")
    assert post(line, ("127.0.0.1", server.server_port), "/x", body, 5.0)[0] == 200
    assert server.got[-1][2] == body and server.length < 64 * 1024


def test_a_text_that_cannot_be_encoded_is_sent_all_the_same(server):
    line = Line(GOOD[0], server.pin, server.server_port, "p", "u")
    assert post(line, ("127.0.0.1", server.server_port), "/x", {"error": "a\ud800b"}, 5.0)[0] == 200
    assert server.got[-1][2] == {"error": "a?b"}


@pytest.mark.parametrize("says, want", [
    ((204, b""), (204, None)), ((302, b""), (302, None)), ((200, b"[1]"), (200, None)), ((200, b"{" * 9), (200, None)),
    ((200, b"[" * 100_000), (200, None)), ((200, b'{"a": "' + b"x" * 200_000 + b'"}'), (200, None))])
def test_odd_answers(server, says, want):
    server.says = says
    assert ask(server) == want


def test_another_certificate_gets_nothing(server):
    with pytest.raises(NoAnswer):
        ask(server, pin="0" * 64)
    assert server.got == []


def test_nobody_there(server):
    server.shutdown()
    server.server_close()
    with pytest.raises(NoAnswer):
        ask(server)


def put(path, text, mode=0o600):
    path.write_text(text)
    path.chmod(mode)
    return path


def test_the_credential_file(tmp_path):
    f = put(tmp_path / "f", "\n".join(GOOD) + "\n")
    assert Line.read(f) == Line(GOOD[0], "ab" * 32, 6974, "ac-6n7os4", "u-1")
    with pytest.raises(FileNotFoundError):
        Line.read(tmp_path / "none")


@pytest.mark.parametrize("n, value", [(0, "taoscol_" + "a" * 43), (0, "taosplc_a b" + "a" * 40), (1, "ab"), (2, "0"), (2, "70000"), (2, "٣"),
                                      (3, "../x"), (3, ""), (4, "a b"), (4, "x" * 200), (4, "u\nmore")])
def test_a_credential_file_that_is_not_right(tmp_path, n, value):
    with pytest.raises(NotUsable):
        Line.read(put(tmp_path / "f", "\n".join([*GOOD[:n], value, *GOOD[n + 1:]])))


@pytest.mark.parametrize("what", ["mode", "link", "pipe", "folder", "long", "bytes"])
def test_something_else_in_its_place(tmp_path, what):
    f = tmp_path / "f"
    if what == "mode":
        put(f, "\n".join(GOOD), 0o644)
    elif what == "link":
        f.symlink_to(put(tmp_path / "g", "\n".join(GOOD)))
    elif what == "pipe":
        os.mkfifo(f)
    elif what == "folder":
        f.mkdir()
    elif what == "long":
        put(f, "x" * 5000)
    else:
        f.write_bytes(b"\xff\xfe")
        f.chmod(0o600)
    with pytest.raises(NotUsable):
        Line.read(f)


@pytest.mark.parametrize("text, want", [("https://taos.local\n", ("taos.local", 6974)), ("https://[fd00::1]:7000/", ("fd00::1", 7000)),
                                        ("http://taos.local", None), ("https://a@b", None), ("https://", None), ("https://x:99999", None), ("https://x:0", None), ("", None),
                                        ("https://a\nhttps://b", None), ("https://a/x", None), ("https://a?", None), ("https://a#b", None), ("https://" + "a" * 64, None),
                                        (" https://a", None), ("https://a\n\n", None)])
def test_the_address(tmp_path, text, want):
    f, me = put(tmp_path / "a", text, 0o644), os.getuid()
    if want:
        assert read_address(6974, path=f, owner=me) == want
        with pytest.raises(NotUsable):  # one of the person's own does not count
            read_address(6974, path=f, owner=me + 1)
        f.chmod(0o666)
        with pytest.raises(NotUsable):
            read_address(6974, path=f, owner=me)
    else:
        with pytest.raises(NotUsable):
            read_address(6974, path=f, owner=me)


def test_the_signature_of_the_hub(tmp_path):
    key = Ed25519PrivateKey.generate()
    pub = put(tmp_path / "hub.pub", key.public_key().public_bytes_raw().hex() + "\n", 0o644)
    message = "taos-session-order-v1\n{ä}".encode()
    sig = key.sign(message).hex()
    me = {"key_file": pub, "owner": os.getuid()}
    assert signed_by_hub(message, sig, **me)
    assert not signed_by_hub(message + b" ", sig, **me)
    assert not signed_by_hub(message, "0" * 128, **me) and not signed_by_hub(message, "x", **me)
    assert not signed_by_hub(message, Ed25519PrivateKey.generate().sign(message).hex(), **me)
    with pytest.raises(NotUsable):  # one the person could have written
        signed_by_hub(message, sig, key_file=pub, owner=os.getuid() + 1)
    pub.chmod(0o666)
    with pytest.raises(NotUsable):
        signed_by_hub(message, sig, **me)


def test_what_openssl_reads_cannot_be_changed_also_without_the_names_in_fcntl(monkeypatch):
    """Some Pythons are built without fcntl.F_ADD_SEALS."""
    for name in ("F_ADD_SEALS", "F_SEAL_SEAL", "F_SEAL_SHRINK", "F_SEAL_GROW", "F_SEAL_WRITE"):
        monkeypatch.delattr(fcntl, name, raising=False)
    fd = controller._sealed("x", b"abc")
    try:
        with pytest.raises(PermissionError):
            os.pwrite(fd, b"z", 0)
        for size in (1, 9):
            with pytest.raises(PermissionError):
                os.ftruncate(fd, size)
        assert os.pread(fd, 9, 0) == b"abc"
    finally:
        os.close(fd)


def test_the_single_file(tmp_path):
    spec = importlib.util.spec_from_file_location("build", ROOT / "scripts/build_session_start.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    data = build.build()
    os.utime(ROOT / "tinyagentos/coding_start/orders.py")
    assert build.build() == data  # the same source, the same bytes
    out = tmp_path / "taos-session-start.pyz"
    out.write_bytes(data)
    # The system's own Python and nothing else; it reads place.json before anything.
    for args, says in ((["launch", "x"], "taOS could not start this"), (["a", "b", "c"], "usage")):
        done = subprocess.run(["/usr/bin/python3", "-I", out, *args], cwd=tmp_path, capture_output=True, text=True, timeout=30, env={"HOME": str(tmp_path)})
        assert done.returncode == 1 and says in done.stderr, done.stderr
