#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""wlclient.py: a tiny Wayland client for the window-fit test. No libraries: it speaks the wire protocol.

  wlclient.py dock HEIGHT                  a bottom layer surface that reserves HEIGHT (the dock's stand-in)
  wlclient.py app APPID WxH [options]      a window that commits its OWN size, as Chromium does

app options:
  --after WxH     once the compositor has activated the window, resize itself (a late size)
  --maximize-late WxH
                  once activated, ask to be maximised and commit WxH before reading the answer
  --stubborn      ignore configure sizes too (never shrinks)
  --min WxH       set_min_size
  --fullscreen    ask for fullscreen before the first commit
  --maximized     ask for maximised before the first commit
  --round N       commit sizes rounded down to a multiple of N, as an app with a size grid does
  --decorated     ask for the compositor's title bar and frame, as Chromium does
"""
import array
import mmap
import os
import socket
import struct
import sys


def string(s):
    b = s.encode() + b"\0"
    return struct.pack("=I", len(b)) + b + b"\0" * (-len(b) % 4)


class Wire:
    def __init__(self):
        path = os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"])
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.next = 2
        self.handlers = {}
        self.buf = b""
        self.globals = {}
        self.done = False
        self.handlers[1] = self.on_display

    def new(self, handler=None):
        oid = self.next
        self.next += 1
        if handler:
            self.handlers[oid] = handler
        return oid

    def send(self, obj, opcode, payload=b"", fds=()):
        msg = struct.pack("=II", obj, ((8 + len(payload)) << 16) | opcode) + payload
        anc = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds))] if fds else []
        self.sock.sendmsg([msg], anc)

    def dispatch(self):
        data = self.sock.recv(65536)
        if not data:
            sys.exit(0)
        self.buf += data
        while len(self.buf) >= 8:
            obj, word = struct.unpack("=II", self.buf[:8])
            size, opcode = word >> 16, word & 0xffff
            if len(self.buf) < size:
                break
            body, self.buf = self.buf[8:size], self.buf[size:]
            if obj in self.handlers:
                self.handlers[obj](opcode, body)

    def on_display(self, opcode, body):
        if opcode == 0:
            obj, code, n = struct.unpack("=III", body[:12])
            sys.exit("wayland error on object %d code %d: %s" % (obj, code, body[12:12 + n - 1].decode()))

    def roundtrip(self):
        self.done = False

        def cb(_op, _body):
            self.done = True
        oid = self.new(cb)
        self.send(1, 0, struct.pack("=I", oid))
        while not self.done:
            self.dispatch()

    def registry(self):
        def on_global(opcode, body):
            if opcode == 0:
                name, n = struct.unpack("=II", body[:8])
                iface = body[8:8 + n - 1].decode()
                version = struct.unpack("=I", body[-4:])[0]
                self.globals.setdefault(iface, (name, version))
        self.reg = self.new(on_global)
        self.send(1, 1, struct.pack("=I", self.reg))
        self.roundtrip()

    def bind(self, iface, version, handler=None):
        name, have = self.globals[iface]
        oid = self.new(handler)
        self.send(self.reg, 0, struct.pack("=I", name) + string(iface) + struct.pack("=II", min(version, have), oid))
        return oid

    def buffer(self, w, h, pattern="solid"):
        """A wl_buffer of w x h (solid, stripes, dark, or light)."""
        size = w * h * 4
        fd = os.memfd_create("wlclient")
        os.ftruncate(fd, size)
        with mmap.mmap(fd, size) as m:
            if pattern == "stripes":
                # 6 px alternating black and white vertical stripes (ARGB8888 little-endian: B G R A).
                row = bytearray()
                for x in range(w):
                    row.extend(b"\xf0\xf0\xf0\xff" if (x // 6) % 2 == 0 else b"\x10\x10\x10\xff")
                row_bytes = bytes(row)
                for _ in range(h):
                    m.write(row_bytes)
            elif pattern == "light":
                row = bytearray()
                for x in range(w):
                    v = 210 + (x * 35) // max(1, w)
                    row.extend(bytes((v, v - 4, v - 8, 255)))
                row_bytes = bytes(row)
                for _ in range(h):
                    m.write(row_bytes)
            elif pattern == "dark":
                row = bytearray()
                for x in range(w):
                    r = 22 + (x * 42) // max(1, w)
                    g = 28 + (x * 36) // max(1, w)
                    b = 46 + (x * 52) // max(1, w)
                    row.extend(bytes((b, g, r, 255)))
                row_bytes = bytes(row)
                for _ in range(h):
                    m.write(row_bytes)
            else:
                m.write(b"\x40\x60\x80\xff" * (w * h))
        pool = self.new()
        self.send(self.shm, 0, struct.pack("=Ii", pool, size), fds=(fd,))
        buf = self.new()
        self.send(pool, 0, struct.pack("=IiiiiI", buf, 0, w, h, w * 4, 0))
        self.send(pool, 1)
        os.close(fd)
        return buf


def size(text):
    w, h = text.lower().split("x")
    return int(w), int(h)


def setup():
    wl = Wire()
    wl.registry()
    wl.compositor = wl.bind("wl_compositor", 4)
    wl.shm = wl.bind("wl_shm", 1)
    wl.surface = wl.new()
    wl.send(wl.compositor, 0, struct.pack("=I", wl.surface))
    return wl


def commit(wl, w, h, pattern="solid"):
    wl.send(wl.surface, 1, struct.pack("=Iii", wl.buffer(w, h, pattern=pattern), 0, 0))
    wl.send(wl.surface, 9, struct.pack("=iiii", 0, 0, w, h))
    wl.send(wl.surface, 6)


def wallpaper(pattern="stripes"):
    """A full-output background layer surface for blur and screenshot tests."""
    wl = setup()
    shell = wl.bind("zwlr_layer_shell_v1", 1)

    def on_configure(opcode, body):
        if opcode == 0:
            serial, w, h = struct.unpack("=III", body[:12])
            wl.send(layer, 6, struct.pack("=I", serial))
            commit(wl, w or 1280, h or 720, pattern=pattern)
            print("wallpaper mapped %dx%d" % (w, h), flush=True)
    layer = wl.new(on_configure)
    # layer 0 = background; anchors top(1)|bottom(2)|left(4)|right(8) = 15; exclusive_zone = -1
    wl.send(shell, 0, struct.pack("=IIII", layer, wl.surface, 0, 0) + string("test-wallpaper"))
    wl.send(layer, 0, struct.pack("=II", 0, 0))
    wl.send(layer, 1, struct.pack("=I", 15))
    wl.send(layer, 2, struct.pack("=i", -1))
    wl.send(wl.surface, 6)
    while True:
        wl.dispatch()


def dock(size, gap=0, edge="bottom", scope="test-dock"):
    """A stand-in dock. Like taos-dock it floats `gap` from its edge and reserves its strip plus that gap."""
    wl = setup()
    shell = wl.bind("zwlr_layer_shell_v1", 1)
    state = {"w": 0}

    def on_configure(opcode, body):
        if opcode == 0:
            serial, w, h = struct.unpack("=III", body[:12])
            wl.send(layer, 6, struct.pack("=I", serial))
            commit(wl, *((w or 800, size) if edge == "bottom" else (size, h or 800)))
            print("dock mapped %dx%d" % (w, h), flush=True)
    layer = wl.new(on_configure)
    # layer 2 = top; anchors top(1) | bottom(2) | left(4) | right(8)
    wl.send(shell, 0, struct.pack("=IIII", layer, wl.surface, 0, 2) + string(scope))
    wl.send(layer, 0, struct.pack("=II", *((0, size) if edge == "bottom" else (size, 0))))
    wl.send(layer, 1, struct.pack("=I", {"bottom": 14, "left": 7}[edge]))
    wl.send(layer, 2, struct.pack("=i", size + gap))
    wl.send(layer, 3, struct.pack("=iiii", 0, 0, gap if edge == "bottom" else 0, gap if edge == "left" else 0))
    wl.send(wl.surface, 6)
    while True:
        wl.dispatch()


def app(appid, first, args):
    after = size(args[args.index("--after") + 1]) if "--after" in args else None
    stubborn = "--stubborn" in args
    grid = int(args[args.index("--round") + 1]) if "--round" in args else 1
    race = size(args[args.index("--maximize-late") + 1]) if "--maximize-late" in args else None
    wl = setup()

    def on_ping(opcode, body):
        if opcode == 0:
            wl.send(base, 3, body[:4])
    base = wl.bind("xdg_wm_base", 4, on_ping)
    st = {"want": first, "cfg": (0, 0), "active": False, "committed": None, "grown": False}

    def on_top(opcode, body):
        if opcode == 0:
            w, h, n = struct.unpack("=iiI", body[:12])
            states = struct.unpack("=%dI" % (n // 4), body[12:12 + n])
            st["cfg"] = (w, h)
            st["active"] = 4 in states
            print("configure %dx%d states=%s" % (w, h, list(states)), flush=True)
        elif opcode == 1:
            sys.exit(0)

    def on_surface(opcode, body):
        if opcode != 0:
            return
        wl.send(xs, 4, body[:4])
        cw, ch = st["cfg"]
        w, h = st["want"]
        if not stubborn and cw > 0 and ch > 0:
            w, h = cw - cw % grid, ch - ch % grid
        if (w, h) != st["committed"]:
            st["committed"] = (w, h)
            st["want"] = (w, h)
            commit(wl, w, h)
            print("commit %dx%d" % (w, h), flush=True)
        else:
            wl.send(wl.surface, 6)
        if after and st["active"] and not st["grown"]:
            # the late size: a second commit, after the window has been shown
            st["grown"] = True
            wl.roundtrip()
            st["want"] = st["committed"] = after
            commit(wl, *after)
            print("late commit %dx%d" % after, flush=True)
        if race and st["active"] and not st["grown"]:
            st["grown"] = True
            wl.roundtrip()
            wl.send(top, 9)
            st["want"] = st["committed"] = race
            commit(wl, *race)
            print("maximise and commit %dx%d" % race, flush=True)

    xs = wl.new(on_surface)
    wl.send(base, 2, struct.pack("=II", xs, wl.surface))
    top = wl.new(on_top)
    wl.send(xs, 1, struct.pack("=I", top))
    wl.send(top, 3, string(appid))
    wl.send(top, 2, string(appid))
    if "--decorated" in args:
        manager = wl.bind("zxdg_decoration_manager_v1", 1)
        deco = wl.new()
        wl.send(manager, 1, struct.pack("=II", deco, top))
        wl.send(deco, 1, struct.pack("=I", 2))   # server side
    if "--min" in args:
        wl.send(top, 8, struct.pack("=ii", *size(args[args.index("--min") + 1])))
    if "--max" in args:
        wl.send(top, 7, struct.pack("=ii", *size(args[args.index("--max") + 1])))
    if "--fullscreen" in args:
        wl.send(top, 11, struct.pack("=I", 0))
    if "--maximized" in args:
        wl.send(top, 9)
    wl.send(wl.surface, 6)
    while True:
        wl.dispatch()


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["dock"]:
        dock(int(a[1]), *([int(a[2])] + a[3:] if len(a) > 2 else []))
    elif a[:1] == ["wallpaper"]:
        wallpaper(a[1] if len(a) > 1 else "stripes")
    elif a[:1] == ["app"]:
        app(a[1], size(a[2]), a[3:])
    else:
        sys.exit(__doc__)
