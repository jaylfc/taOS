# SPDX-License-Identifier: AGPL-3.0-or-later
"""`taos-power picture`: a picture of what the screensaver shows now. The picture program gives it of its own windows
through a socket in the person's runtime folder (native/scene/saver/still.h), so it works above the lock screen too and
never holds the desktop or the lock screen."""
import os
import socket
import sys

SECONDS = 15
PNG = b"\x89PNG\r\n\x1a\n"
END = b"IEND\xaeB`\x82"         # the last bytes of a whole one


def path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent", "taos-saver.sock")


def fetch():
    """The PNG, or None when no picture is up."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(SECONDS)
        try:
            s.connect(path())
        except (FileNotFoundError, ConnectionRefusedError):
            return None
        parts = []
        while part := s.recv(1 << 20):
            parts.append(part)
    data = b"".join(parts)
    if data and not (data.startswith(PNG) and data.endswith(END)):
        raise OSError("only a part of the picture came")
    return data or None


def command(args):
    if len(args) != 1 or args[0].startswith("-"):
        print("usage: taos-power picture <file.png>", file=sys.stderr)
        return 2
    try:
        data = fetch()
        if data is None:
            print("taos-power: the screensaver is not on the screen", file=sys.stderr)
            return 1
        # It may show names and messages: for this account only, also when the file was there before.
        fd = os.open(args[0], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            os.fchmod(fd, 0o600)
            f.write(data)
    except OSError as e:
        print("taos-power: no picture: %s" % e, file=sys.stderr)
        return 1
    return 0
