"""short_socket_dir: a unix socket folder that survives a long TMPDIR."""

import os
import shutil
import socket
import stat
import tempfile

import pytest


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


def test_a_temp_folder_shorter_than_tmp_is_tried_before_the_prefix_is_refused(monkeypatch):
    """A prefix that only fits in the normal temp folder must not be refused."""
    from _short_socket_dir import short_socket_dir

    asked = []

    def fake_mkdtemp(prefix, dir):
        asked.append(dir)
        return f"{dir}/{prefix}12345678"

    # /t cannot be made without root, so only the choice of folder is checked:
    # /t/ + 55 + 8 = 66 bytes fits with the 40 bytes of room, /tmp/ + 55 + 8 = 68 does not.
    monkeypatch.setattr(tempfile, "tempdir", "/t")
    monkeypatch.setattr(tempfile, "mkdtemp", fake_mkdtemp)
    assert str(short_socket_dir("p" * 55)) == "/t/" + "p" * 55 + "12345678"
    assert asked == ["/t"]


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


def test_a_prefix_too_long_for_any_folder_fails_with_a_clear_message(tmp_path, monkeypatch):
    """A prefix so long that even /tmp cannot hold a socket name must fail loudly.

    The /tmp fallback used to be returned without the length check, so a long
    prefix came back too long again and the bind failed far from the cause.
    """
    from _short_socket_dir import short_socket_dir

    made = []
    real_mkdtemp = tempfile.mkdtemp

    def recording_mkdtemp(*args, **kwargs):
        made.append(real_mkdtemp(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(tempfile, "mkdtemp", recording_mkdtemp)
    deep = tmp_path / ("x" * max(1, 130 - len(str(tmp_path)) - 1))
    deep.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(deep))
    try:
        # 60: /tmp/ + prefix + 8 random characters = 73 bytes, + 40 room > 107.
        # 300: longer than a file name may be, so mkdtemp itself would fail.
        for length in (60, 300):
            with pytest.raises(ValueError, match="short enough"):
                short_socket_dir("p" * length)
        assert [p for p in made if os.path.exists(p)] == []
    finally:
        for path in made:
            shutil.rmtree(path, ignore_errors=True)
