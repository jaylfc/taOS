# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small Wayland client for ext-idle-notify-v1 (no swayidle, no pywayland).

The compositor tells us when the seat has been idle for a given time (`idled`) and when input
comes back (`resumed`). KWin counts a Wayland idle inhibitor (a video player, a presentation)
as activity, so a notification made here already honours it.

Wire format: each message is object id (u32), then (size << 16 | opcode) (u32), then arguments;
strings are a u32 length including the NUL, the bytes, and padding to 4.
"""
import os
import socket
import struct

DISPLAY = 1
REGISTRY, CALLBACK, SEAT, NOTIFIER = 2, 3, 4, 5      # object ids this client picks
FIRST_NOTIFICATION = 6


class IdleError(Exception):
    """The compositor is not reachable or lacks ext_idle_notifier_v1."""


class Unsupported(IdleError):
    pass


def _string(s):
    b = s.encode() + b"\0"
    return struct.pack("<I", len(b)) + b + b"\0" * (-len(b) % 4)


def _message(obj, opcode, payload=b""):
    return struct.pack("<II", obj, ((8 + len(payload)) << 16) | opcode) + payload


def socket_path():
    name = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
    if os.path.isabs(name):
        return name
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        raise IdleError("XDG_RUNTIME_DIR is not set")
    return os.path.join(runtime, name)


class IdleClient:
    def __init__(self, path=None):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.buf = b""
        self.next_id = FIRST_NOTIFICATION
        self.notifications = {}      # object id -> timeout ms
        self.watching = None         # object id of the watch timer, which arm() leaves alone
        self.probing = None          # object id of the probe timer
        self.pulsing = None          # object id of the pulse timer
        self.waiting = None          # object id of the moved sleep timer
        try:
            self.sock.settimeout(5)
            self.sock.connect(path or socket_path())
            self._handshake()
        except Unsupported:
            self.sock.close()
            raise
        except (OSError, struct.error) as e:
            self.sock.close()
            raise IdleError("cannot talk to the compositor: %s" % e)
        self.sock.setblocking(False)

    def fileno(self):
        return self.sock.fileno()

    def close(self):
        self.sock.close()

    def _handshake(self):
        self.sock.sendall(_message(DISPLAY, 1, struct.pack("<I", REGISTRY)) + _message(DISPLAY, 0, struct.pack("<I", CALLBACK)))
        globals_, done = {}, False
        while not done:
            for obj, op, body in self._read():
                if obj == REGISTRY and op == 0:
                    name, n = struct.unpack("<II", body[:8])
                    iface = body[8:8 + n - 1].decode()
                    (version,) = struct.unpack("<I", body[8 + ((n + 3) & ~3):12 + ((n + 3) & ~3)])
                    globals_[iface] = (name, version)
                elif obj == CALLBACK and op == 0:
                    done = True
        for iface in ("wl_seat", "ext_idle_notifier_v1"):
            if iface not in globals_:
                raise Unsupported("the compositor does not offer %s" % iface)
        self.version = globals_["ext_idle_notifier_v1"][1]      # 2 would have input-only timers (KWin 6.3.6: 1)
        for oid, iface in ((SEAT, "wl_seat"), (NOTIFIER, "ext_idle_notifier_v1")):
            name = globals_[iface][0]
            self.sock.sendall(_message(REGISTRY, 0, struct.pack("<I", name) + _string(iface) + struct.pack("<II", 1, oid)))

    def _read(self):
        """Complete messages as (object, opcode, body); [] when nothing is ready. Raises IdleError when the compositor is gone."""
        try:
            data = self.sock.recv(65536)
        except BlockingIOError:
            data = None
        except socket.timeout:
            raise IdleError("the compositor did not answer")
        except OSError as e:
            raise IdleError("lost the compositor: %s" % e)
        if data == b"":
            raise IdleError("the compositor closed the connection")
        if data:
            self.buf += data
        out = []
        while len(self.buf) >= 8:
            obj, word = struct.unpack("<II", self.buf[:8])
            size = word >> 16
            if size < 8 or len(self.buf) < size:
                break
            out.append((obj, word & 0xFFFF, self.buf[8:size]))
            self.buf = self.buf[size:]
        return out

    def arm(self, timeouts_ms):
        """Replace every notification with one per timeout."""
        self.disarm()
        for ms in timeouts_ms:
            oid = self.next_id
            self.next_id += 1
            self.notifications[oid] = ms
            try:
                self.sock.sendall(_message(NOTIFIER, 1, struct.pack("<III", oid, ms, SEAT)))
            except OSError as e:
                raise IdleError("lost the compositor: %s" % e)

    def disarm(self):
        for oid in list(self.notifications):
            try:
                self.sock.sendall(_message(oid, 0))
            except OSError as e:
                raise IdleError("lost the compositor: %s" % e)
        self.notifications.clear()

    def watch(self, ms):
        """Keep one more timer of `ms`, reported as timeout 0; ms 0 drops it. An existing one is left as it is."""
        try:
            if ms and self.watching is None:
                self.watching, self.next_id = self.next_id, self.next_id + 1
                self.sock.sendall(_message(NOTIFIER, 1, struct.pack("<III", self.watching, ms, SEAT)))
            elif not ms and self.watching is not None:
                self.sock.sendall(_message(self.watching, 0))
                self.watching = None
        except OSError as e:
            raise IdleError("lost the compositor: %s" % e)

    def probe(self, ms):
        """A new timer of `ms`, reported as timeout -1; the one before it is dropped."""
        try:
            if self.probing is not None:
                self.sock.sendall(_message(self.probing, 0))
            self.probing, self.next_id = self.next_id, self.next_id + 1
            self.sock.sendall(_message(NOTIFIER, 1, struct.pack("<III", self.probing, ms, SEAT)))
        except OSError as e:
            raise IdleError("lost the compositor: %s" % e)

    def later(self, ms):
        """A new timer of `ms`, reported as timeout -3; the one before it is dropped. arm() leaves it alone."""
        try:
            if self.waiting is not None:
                self.sock.sendall(_message(self.waiting, 0))
            self.waiting, self.next_id = self.next_id, self.next_id + 1
            self.sock.sendall(_message(NOTIFIER, 1, struct.pack("<III", self.waiting, ms, SEAT)))
        except OSError as e:
            raise IdleError("lost the compositor: %s" % e)

    def pulse(self):
        """A new timer of 1 ms, reported as timeout -2, to hear of input that goes on: it goes idle in the first gap
        and the next input resumes it. Dropped at that first resume, so a moving pointer is not a stream of events."""
        try:
            if self.pulsing is not None:
                self.sock.sendall(_message(self.pulsing, 0))
            self.pulsing, self.next_id = self.next_id, self.next_id + 1
            self.sock.sendall(_message(NOTIFIER, 1, struct.pack("<III", self.pulsing, 1, SEAT)))
        except OSError as e:
            raise IdleError("lost the compositor: %s" % e)

    def events(self):
        """Read what the compositor sent: [(timeout_ms, 'idled' | 'resumed')]."""
        out = []
        for obj, op, body in self._read():
            if obj == DISPLAY and op == 0:
                oid, code, n = struct.unpack("<III", body[:12])
                raise IdleError("compositor error %d: %s" % (code, body[12:12 + n - 1].decode(errors="replace")))
            if (obj in self.notifications or obj in (self.watching, self.probing, self.pulsing, self.waiting)) and op in (0, 1):
                ms = (-1 if obj == self.probing else -2 if obj == self.pulsing else -3 if obj == self.waiting
                      else self.notifications.get(obj, 0))
                out.append((ms, "idled" if op == 0 else "resumed"))
                if ms == -2 and op == 1:
                    try:
                        self.sock.sendall(_message(self.pulsing, 0))
                    except OSError as e:
                        raise IdleError("lost the compositor: %s" % e)
                    self.pulsing = None
        return out
