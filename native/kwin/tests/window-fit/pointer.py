#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A real pointer in a private KWin (its fake input protocol): the compositor must have been started with
KWIN_WAYLAND_NO_PERMISSION_CHECKS=1. Never point this at a person's session."""
import os
import struct
import time

from wlclient import Wire, string

BTN_LEFT = 0x110


class Pointer:
    def __init__(self, runtime_dir, display):
        saved = {k: os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY")}
        os.environ.update(XDG_RUNTIME_DIR=runtime_dir, WAYLAND_DISPLAY=display)
        try:
            self.wl = Wire()
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None) if v is None else os.environ.update({k: v})
        self.wl.registry()
        self.fake = self.wl.bind("org_kde_kwin_fake_input", 4)
        self.wl.send(self.fake, 0, string("taos-test") + string("test"))
        self.wl.roundtrip()

    def move(self, x, y):
        self.wl.send(self.fake, 9, struct.pack("=ii", int(x * 256), int(y * 256)))
        self.wl.roundtrip()

    def button(self, down):
        self.wl.send(self.fake, 2, struct.pack("=II", BTN_LEFT, 1 if down else 0))
        self.wl.roundtrip()

    def drag(self, x, y, dx, dy):
        self.move(x, y)
        time.sleep(0.15)
        self.button(True)
        time.sleep(0.2)
        for i in range(1, 9):
            self.move(x + dx * i / 8, y + dy * i / 8)
            time.sleep(0.03)
        time.sleep(0.15)
        self.button(False)
        time.sleep(0.4)

    def click(self, x, y):
        self.move(x, y)
        time.sleep(0.15)
        self.button(True)
        time.sleep(0.05)
        self.button(False)
        time.sleep(0.5)
