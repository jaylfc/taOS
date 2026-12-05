"""Tests for the taosctl agents term tty bridge."""

from __future__ import annotations

import fcntl
import os
import pty
import struct
import termios


def _term():
    from tinyagentos.cli.taosctl import term

    return term


def test_term_resize_reaches_pty():
    """A window resize applies TIOCSWINSZ to the PTY master.

    The bridge must not only send a resize frame to the server; it must also
    resize the local kernel PTY so the remote shell sees the new geometry.
    """
    term = _term()
    master_fd, slave_fd = pty.openpty()
    try:
        calls = []

        def fake_ioctl(fd, request, data):
            calls.append((fd, request, data))

        fcntl.ioctl = fake_ioctl
        try:
            term.handle_resize(master_fd, 50, 130, lambda frame: None)
        finally:
            fcntl.ioctl = __import__("fcntl").ioctl

        applied = [
            c for c in calls if c[0] == master_fd and c[1] == termios.TIOCSWINSZ
        ]
        assert applied, "no TIOCSWINSZ applied to the PTY master"
        rows, cols, _, _ = struct.unpack("HHHH", applied[0][2])
        assert (rows, cols) == (50, 130), (rows, cols)
    finally:
        os.close(master_fd)
        os.close(slave_fd)


def test_term_handle_resize_sends_frame():
    """The resize handler sends a resize WebSocket frame to the server."""
    term = _term()
    master_fd, slave_fd = pty.openpty()
    try:
        frames = []
        term.handle_resize(master_fd, 44, 132, frames.append)
        assert len(frames) == 1
        import json as _json

        frame = _json.loads(frames[0])
        assert frame == {"type": "resize", "rows": 44, "cols": 132}
    finally:
        os.close(master_fd)
        os.close(slave_fd)


def test_term_build_resize_frame():
    term = _term()
    assert term.build_resize_frame(24, 80) == '{"type": "resize", "rows": 24, "cols": 80}'


def test_term_launch_shortcut_extracts_token(monkeypatch):
    term = _term()

    class FakeClient:
        base_url = "http://127.0.0.1:6969"

        def post(self, path, body=None, json=None):
            assert path == "/api/agents/alice/shortcuts/2/launch"
            return {"redirect_url": "http://127.0.0.1:6969/redeem?t=abcdef123456",
                    "expires_in": 30}

    token = term.launch_shortcut(FakeClient(), "alice", 2)
    assert token == "abcdef123456"
