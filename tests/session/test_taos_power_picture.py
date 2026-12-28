# SPDX-License-Identifier: AGPL-3.0-or-later
"""`taos-power picture`: the real command against a stand-in for the picture program's socket."""
import pathlib
import socket
import subprocess
import threading

import pytest

POWER = pathlib.Path(__file__).resolve().parents[2] / "native" / "kwin" / "power" / "taos-power"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 9000 + b"IEND\xaeB`\x82"


def picture(run, *args):
    return subprocess.run([str(POWER), "picture", *args], capture_output=True, text=True, timeout=30,
                          env={"XDG_RUNTIME_DIR": str(run), "HOME": str(run), "PATH": "/usr/bin:/bin"})


@pytest.fixture
def program(tmp_path):
    """Serves one answer on the socket."""
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(tmp_path / "taos-saver.sock"))
    server.listen()

    def serve(answer):
        def one():
            c, _ = server.accept()
            with c:
                c.sendall(answer)
        threading.Thread(target=one, daemon=True).start()
    yield serve
    server.close()


def test_saves_the_whole_picture_for_this_account_only(tmp_path, program):
    out = tmp_path / "a.png"
    out.write_bytes(b"older")
    out.chmod(0o644)
    program(PNG)
    r = picture(tmp_path, str(out))
    assert r.returncode == 0, r.stderr
    assert out.read_bytes() == PNG and out.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("answer", [b"", PNG[:-20], b"something else"])
def test_no_whole_picture_no_file(tmp_path, program, answer):
    program(answer)
    r = picture(tmp_path, str(tmp_path / "a.png"))
    assert r.returncode == 1 and r.stderr.startswith("taos-power: ") and not (tmp_path / "a.png").exists()


def test_not_on_the_screen(tmp_path):
    r = picture(tmp_path, str(tmp_path / "a.png"))
    assert r.returncode == 1 and "not on the screen" in r.stderr
    left = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)        # the socket of a program that was killed
    left.bind(str(tmp_path / "taos-saver.sock"))
    left.close()
    r = picture(tmp_path, str(tmp_path / "a.png"))
    assert r.returncode == 1 and "not on the screen" in r.stderr and not (tmp_path / "a.png").exists()


@pytest.mark.parametrize("args", [(), ("a", "b"), ("--help",)])
def test_wrong_arguments(tmp_path, args):
    assert picture(tmp_path, *args).returncode == 2
