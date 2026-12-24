# SPDX-License-Identifier: AGPL-3.0-or-later
"""A keyboard and pointer in the OUTER sway, so keys and clicks reach the nested KWin as real hardware would.

Speaks the Wayland wire protocol itself (virtual-keyboard and virtual-pointer). Keys are sent as ordinary US
evdev codes: KWin's nested backend reads the codes with its own layout, so a made-up keymap (wtype) types rubbish.
"""
import os
import socket
import struct
import time

KEYMAP = (b'xkb_keymap {\n xkb_keycodes { include "evdev+aliases(qwerty)" };\n xkb_types { include "complete" };\n'
          b' xkb_compat { include "complete" };\n xkb_symbols { include "pc+us+inet(evdev)" };\n};\n\0')
ENTER = 28
CODES = dict(zip("1234567890", range(2, 12)))
for row, start in (("qwertyuiop", 16), ("asdfghjkl", 30), ("zxcvbnm", 44)):
    CODES.update(zip(row, range(start, start + len(row))))


class OuterInput:
    def __init__(self, runtime_dir, display):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(os.path.join(runtime_dir, display))
        self.next_id = 2
        self.buf = b""
        registry = self.new_id()
        self.send(1, 1, struct.pack("<I", registry))
        found = {}
        for obj, opcode, body in self.sync():
            if obj == registry and opcode == 0:
                name, length = struct.unpack_from("<II", body)
                found[body[8:8 + length - 1].decode()] = name

        def bind(interface):
            raw = interface.encode() + b"\0"
            new = self.new_id()
            self.send(registry, 0, struct.pack("<II", found[interface], len(raw)) + raw.ljust(-(-len(raw) // 4) * 4, b"\0")
                      + struct.pack("<II", 1, new))
            return new

        seat = bind("wl_seat")
        keyboards = bind("zwp_virtual_keyboard_manager_v1")
        pointers = bind("zwlr_virtual_pointer_manager_v1")
        self.keyboard = self.new_id()
        self.send(keyboards, 0, struct.pack("<II", seat, self.keyboard))
        fd = os.memfd_create("keymap")
        os.write(fd, KEYMAP)
        self.send(self.keyboard, 0, struct.pack("<II", 1, len(KEYMAP)), [fd])
        os.close(fd)
        self.pointer = self.new_id()
        self.send(pointers, 0, struct.pack("<II", seat, self.pointer))
        self.sync()

    def new_id(self):
        self.next_id += 1
        return self.next_id - 1

    def send(self, obj, opcode, payload=b"", fds=()):
        msg = struct.pack("<II", obj, (8 + len(payload)) << 16 | opcode) + payload
        if fds:
            socket.send_fds(self.sock, [msg], list(fds))
        else:
            self.sock.sendall(msg)

    def sync(self):
        """Round trip: every event up to the callback."""
        done = self.new_id()
        self.send(1, 0, struct.pack("<I", done))
        events = []
        while True:
            while len(self.buf) >= 8:
                obj, word = struct.unpack_from("<II", self.buf)
                size, opcode = word >> 16, word & 0xffff
                if len(self.buf) < size:
                    break
                body, self.buf = self.buf[8:size], self.buf[size:]
                if obj == done:
                    return events
                if obj == 1 and opcode == 0:
                    raise RuntimeError("outer compositor error: %r" % body)
                events.append((obj, opcode, body))
            data, fds, _, _ = socket.recv_fds(self.sock, 65536, 8)
            for fd in fds:
                os.close(fd)
            if not data:
                raise RuntimeError("outer compositor closed the connection")
            self.buf += data

    def now(self):
        return int(time.monotonic() * 1000) & 0xffffffff

    def key(self, code):
        for state in (1, 0):
            self.send(self.keyboard, 1, struct.pack("<III", self.now(), code, state))
            self.sync()
            time.sleep(0.03)

    def type_line(self, text):
        for ch in text:
            self.key(CODES[ch])
        self.key(ENTER)

    def move(self, x, y, width, height):
        self.send(self.pointer, 1, struct.pack("<IIIII", self.now(), x, y, width, height))
        self.send(self.pointer, 4)
        self.sync()

    def click(self):
        for state in (1, 0):
            self.send(self.pointer, 2, struct.pack("<III", self.now(), 0x110, state))
            self.send(self.pointer, 4)
            self.sync()
            time.sleep(0.05)

    def close(self):
        self.sock.close()
