# SPDX-License-Identifier: AGPL-3.0-or-later
"""A fake Wayland compositor that speaks only what taos-power needs: wl_registry, wl_seat,
ext_idle_notifier_v1 and ext_idle_notification_v1 (wire format per the Wayland protocol).

It records which idle notifications are armed (timeout in ms), lets a test fire idled or resumed
events, and accepts a new client after the old one leaves. Never touches a real compositor.
"""
import os
import socket
import struct
import threading
import time

NOTIFIER = "ext_idle_notifier_v1"
SEAT = "wl_seat"


def _str(s):
    b = s.encode() + b"\0"
    return struct.pack("<I", len(b)) + b + b"\0" * (-len(b) % 4)


def _msg(obj, opcode, payload=b""):
    return struct.pack("<II", obj, ((8 + len(payload)) << 16) | opcode) + payload


class FakeCompositor:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.armed = {}          # notification object id -> timeout in ms
        self.history = []        # ("arm", ms) / ("destroy", ms) in order
        self.clients = 0
        self.iface = {}          # object id -> interface name
        self.conn = None
        self.auto_below = 0      # timers shorter than this (ms) fire `idled` by themselves, as KWin would
        self.inhibited = False   # a Wayland idle inhibitor: nothing new fires and input is not reported
        self.idled = set()       # notification ids that have fired and not resumed
        self.last_input = 0.0
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if os.path.exists(path):
            os.unlink(path)
        self.srv.bind(path)
        self.srv.listen(4)
        self.stop = False
        threading.Thread(target=self._accept, daemon=True).start()

    def timeouts(self):
        with self.lock:
            return sorted(self.armed.values())

    def fire(self, timeout_ms, event):
        """event: 'idled' or 'resumed' for the armed notification with this timeout."""
        with self.lock:
            ids = [i for i, t in self.armed.items() if t == timeout_ms]
            assert ids, "no armed notification for %s ms (armed: %s)" % (timeout_ms, sorted(self.armed.values()))
            self.idled.add(ids[0]) if event == "idled" else self.idled.discard(ids[0])
            self.conn.sendall(_msg(ids[0], 0 if event == "idled" else 1))

    def input(self):
        """A key: `resumed` on every timer that had gone idle, and the short ones count again."""
        with self.lock:
            if self.inhibited:
                return
            self.last_input = time.monotonic()
            done, self.idled = self.idled, set()
            for nid in done & set(self.armed):
                self.conn.sendall(_msg(nid, 1))
                self._later(nid, self.armed[nid])

    def _later(self, nid, ms):
        if ms >= self.auto_below:
            return

        def fire():
            with self.lock:
                if nid not in self.armed or self.inhibited or nid in self.idled:
                    return
                left = self.last_input + ms / 1000.0 - time.monotonic()
                if left > 0:                    # input since: the count started again
                    threading.Timer(left, fire).start()
                    return
                self.idled.add(nid)
                try:
                    self.conn.sendall(_msg(nid, 0))
                except OSError:
                    pass

        threading.Timer(ms / 1000.0, fire).start()

    def close(self):
        self.stop = True
        try:
            self.srv.close()
        except OSError:
            pass

    def drop_client(self):
        with self.lock:
            if self.conn:
                self.conn.shutdown(socket.SHUT_RDWR)     # close() alone would not wake the serving thread
                self.conn.close()

    def _accept(self):
        while not self.stop:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            with self.lock:
                self.conn = c
                self.armed.clear()
                self.idled.clear()
                self.iface = {1: "wl_display"}
                self.clients += 1
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        buf = b""
        while True:
            try:
                data = c.recv(65536)
            except OSError:
                return
            if not data:
                return
            buf += data
            while len(buf) >= 8:
                obj, word = struct.unpack("<II", buf[:8])
                size, op = word >> 16, word & 0xFFFF
                if len(buf) < size:
                    break
                body, buf = buf[8:size], buf[size:]
                with self.lock:
                    self._handle(c, obj, op, body)

    def _handle(self, c, obj, op, body):
        kind = self.iface.get(obj)
        if kind == "wl_display" and op == 1:            # get_registry(new_id)
            (rid,) = struct.unpack("<I", body)
            self.iface[rid] = "wl_registry"
            for name, (iface, ver) in enumerate([(SEAT, 7), (NOTIFIER, 1)], 1):
                c.sendall(_msg(rid, 0, struct.pack("<I", name) + _str(iface) + struct.pack("<I", ver)))
        elif kind == "wl_display" and op == 0:          # sync(new_id)
            (cb,) = struct.unpack("<I", body)
            c.sendall(_msg(cb, 0, struct.pack("<I", 0)) + _msg(1, 1, struct.pack("<I", cb)))
        elif kind == "wl_registry" and op == 0:         # bind(name, interface, version, new_id)
            (name,) = struct.unpack("<I", body[:4])
            (n,) = struct.unpack("<I", body[4:8])
            padded = (n + 3) & ~3
            iface = body[8:8 + n - 1].decode()
            (nid,) = struct.unpack("<I", body[8 + padded + 4:8 + padded + 8])
            assert iface in (SEAT, NOTIFIER) and name == (1 if iface == SEAT else 2), (iface, name)
            self.iface[nid] = iface
        elif kind == NOTIFIER and op == 1:              # get_idle_notification(id, timeout, seat)
            nid, ms, seat = struct.unpack("<III", body)
            assert self.iface.get(seat) == SEAT, "the seat object must be the bound wl_seat"
            self.iface[nid] = "ext_idle_notification_v1"
            self.armed[nid] = ms
            self.history.append(("arm", ms))
            self._later(nid, ms)
        elif kind == "ext_idle_notification_v1" and op == 0:   # destroy
            ms = self.armed.pop(obj, None)
            self.history.append(("destroy", ms))
            c.sendall(_msg(1, 1, struct.pack("<I", obj)))      # wl_display.delete_id


def wait_for(cond, timeout=8.0, what="condition"):
    end = time.time() + timeout
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.05)
    raise AssertionError("timed out waiting for " + what)
