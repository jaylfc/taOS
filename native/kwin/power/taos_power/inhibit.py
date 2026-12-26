# SPDX-License-Identifier: AGPL-3.0-or-later
"""The inhibit cookies: who asked the screen to stay on, and for what.

A browser playing a video asks org.freedesktop.ScreenSaver.Inhibit and gets a cookie; it gives the
cookie back with UnInhibit when the video stops. A client that leaves the bus (a crash) loses its
cookies, so a dead browser can never keep the screen on.
"""


def is_video(application, reason):
    """Return True when *reason* or *application* identifies a video request.

    Reason matches (case‑insensitive):
      - "Video Wake Lock"       – Chromium and friends
      - "Playing video" / "video-playing" – Firefox

    Application matches (last part of the name, without ``.desktop``):
      - mpv, vlc, org.videolan.VLC, haruna, celluloid, totem, kodi
    """
    reason_lower = reason.lower() if reason else ""

    video_players = {
        "mpv",
        "vlc",
        "org.videolan.vlc",
        "haruna",
        "celluloid",
        "totem",
        "kodi",
    }
    if "/" in application:
        app_last = application.split("/")[-1].lower()
    else:
        app_last = application.lower()
    app_last = app_last.replace(".desktop", "")
    if app_last in video_players:
        return True

    if not reason:
        return False

    if "video wake lock" in reason_lower:
        return True

    if "playing video" in reason_lower or "video-playing" in reason_lower:
        return True

    return False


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
