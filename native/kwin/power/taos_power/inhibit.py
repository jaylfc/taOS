# SPDX-License-Identifier: AGPL-3.0-or-later
"""The inhibit cookies: who asked the screen to stay on, and for what.

A browser playing a video asks org.freedesktop.ScreenSaver.Inhibit and gets a cookie; it gives the
cookie back with UnInhibit when the video stops. A client that leaves the bus (a crash) loses its
cookies, so a dead browser can never keep the screen on.
"""


VIDEO_REASONS = ("video wake lock", "playing video", "video-playing")      # Chromium, Firefox, Firefox's topic
VIDEO_PLAYERS = {"mpv", "vlc", "haruna", "celluloid", "totem", "kodi"}


def is_video(application, reason):
    """True when the request is for a video somebody watches. Anything else (a chat app, music, a call, a download,
    no reason at all) is not: it may hold back sleep, never the screensaver."""
    program = application.rsplit("/", 1)[-1].lower().removesuffix(".desktop").rsplit(".", 1)[-1]     # org.videolan.VLC
    reason = reason.lower()
    return program in VIDEO_PLAYERS or any(known in reason for known in VIDEO_REASONS)


class InhibitError(Exception):
    pass


class InhibitTable:
    def __init__(self, on_change=None):
        self._by_cookie = {}          # cookie -> (owner, application, reason)
        self._next = 1
        self._on_change = on_change

    def __len__(self):
        return len(self._by_cookie)

    def holders(self):
        return [
            {"cookie": c, "application": a, "reason": r, "video": is_video(a, r)}
            for c, (_, a, r) in sorted(self._by_cookie.items())
        ]

    def has_video(self):
        return any(is_video(a, r) for _, a, r in self._by_cookie.values())

    def add(self, owner, application, reason):
        cookie = self._next
        self._next += 1
        self._by_cookie[cookie] = (owner, str(application), str(reason))
        self._changed()
        return cookie

    def remove(self, cookie, owner):
        """Give a cookie back. Only the client that got it may."""
        held = self._by_cookie.get(int(cookie))
        if held is None:
            raise InhibitError("no such inhibit cookie: %d" % cookie)
        if held[0] != owner:
            raise InhibitError("inhibit cookie %d belongs to another client" % cookie)
        del self._by_cookie[int(cookie)]
        self._changed()

    def drop_owner(self, owner):
        gone = [c for c, (o, _, _) in self._by_cookie.items() if o == owner]
        for c in gone:
            del self._by_cookie[c]
        if gone:
            self._changed()
        return len(gone)

    def _changed(self):
        if self._on_change:
            self._on_change()
