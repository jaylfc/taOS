"""short_socket_dir: a unix socket folder that survives a long TMPDIR."""

import os
import shutil
import socket
import stat
import tempfile


def _bind(path) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.bind(str(path))


def test_a_long_temp_folder_still_gives_a_bindable_private_dir(tmp_path, monkeypatch):
    from _short_socket_dir import short_socket_dir

    deep = tmp_path / ("x" * max(1, 130 - len(str(tmp_path)) - 1))
    deep.mkdir()
    assert len(str(deep)) >= 130
    monkeypatch.setattr(tempfile, "tempdir", str(deep))

    d = short_socket_dir("ssd-")
    try:
        _bind(d / "desktop-sso.sock")
        assert stat.S_IMODE(d.stat().st_mode) == 0o700
        assert d.name.startswith("ssd-")
        assert os.listdir(deep) == []  # nothing left behind in the long folder
    finally:
        shutil.rmtree(d)


def test_a_short_temp_folder_is_used_as_it_is(monkeypatch):
    from _short_socket_dir import short_socket_dir

    base = tempfile.mkdtemp(prefix="ssd-", dir="/tmp")
    monkeypatch.setattr(tempfile, "tempdir", base)
    try:
        d = short_socket_dir("ssd-")
        assert str(d.parent) == base
        _bind(d / "desktop-sso.sock")
    finally:
        shutil.rmtree(base)


def test_the_limit_is_counted_in_bytes(monkeypatch):
    """A folder that is short in characters but long in bytes must not be used."""
    from _short_socket_dir import short_socket_dir

    base = tempfile.mkdtemp(prefix="ssd-", dir="/tmp")
    wide = os.path.join(base, "é" * 25)  # fits counted in characters, not in bytes
    os.mkdir(wide)
    monkeypatch.setattr(tempfile, "tempdir", wide)
    try:
        d = short_socket_dir("ssd-")
        try:
            assert str(d.parent) == "/tmp"
            _bind(d / "desktop-sso.sock")
        finally:
            shutil.rmtree(d)
    finally:
        shutil.rmtree(base)
