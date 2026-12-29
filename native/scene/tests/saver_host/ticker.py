# SPDX-License-Identifier: AGPL-3.0-or-later
"""A one pixel surface in the OUTER sway that redraws all the time.

Without it the nested KWin stops painting for good as soon as one of its frames changes nothing on screen (the quirk
kwin/tests/saver-lock describes; its sway setting is not enough when the program under test is fully covering another
window): no client gets another frame callback. With something always drawing, sway keeps presenting and KWin goes on.
It is one transparent pixel in the bottom right corner and is not part of anything that is tested.
"""
import os
import socket
import struct
import threading

from outer_input import OuterInput


class Ticker(OuterInput):
    def __init__(self, runtime_dir, display):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(os.path.join(runtime_dir, display))
        self.next_id, self.buf, self.stopping = 2, b"", False
        registry = self.new_id()
        self.send(1, 1, struct.pack("<I", registry))
        found = {}
        for obj, opcode, body in self.sync():
            if obj == registry and opcode == 0:
                name, length = struct.unpack_from("<II", body)
                found[body[8:8 + length - 1].decode()] = name

        def bind(interface, version=1):
            raw = interface.encode() + b"\0"
            new = self.new_id()
            self.send(registry, 0, struct.pack("<II", found[interface], len(raw))
                      + raw.ljust(-(-len(raw) // 4) * 4, b"\0") + struct.pack("<II", version, new))
            return new

        compositor, shm, shell = bind("wl_compositor", 4), bind("wl_shm"), bind("zwlr_layer_shell_v1")
        fd = os.memfd_create("tick")
        os.ftruncate(fd, 4)
        pool = self.new_id()
        self.send(shm, 0, struct.pack("<Ii", pool, 4), [fd])
        os.close(fd)
        self.buffer = self.new_id()
        self.send(pool, 0, struct.pack("<IiiiiI", self.buffer, 0, 1, 1, 4, 0))
        self.surface = self.new_id()
        self.send(compositor, 0, struct.pack("<I", self.surface))
        layer = self.new_id()
        name = b"tick\0"
        self.send(shell, 0, struct.pack("<IIII", layer, self.surface, 0, 3) + struct.pack("<I", len(name))
                  + name.ljust(8, b"\0"))
        self.send(layer, 0, struct.pack("<II", 1, 1))     # set_size
        self.send(layer, 1, struct.pack("<I", 2 | 8))     # bottom right
        self.send(self.surface, 6)
        for obj, opcode, body in self.sync():
            if obj == layer and opcode == 0:
                self.send(layer, 6, body[:4])             # ack_configure
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        try:
            while not self.stopping:
                self.send(self.surface, 1, struct.pack("<Iii", self.buffer, 0, 0))
                self.send(self.surface, 9, struct.pack("<iiii", 0, 0, 1, 1))     # damage_buffer
                self.send(self.surface, 6)
                self.sync()
                threading.Event().wait(0.03)
        except (OSError, RuntimeError):
            pass    # the compositor is going away

    def stop(self):
        self.stopping = True
        self.thread.join(2)
        self.sock.close()
