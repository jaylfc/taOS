// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

struct kde_lockscreen_overlay_v1;
struct wl_surface;

// kde_lockscreen_overlay_v1: KWin shows a surface above the lock screen only when it asked for it. KWin
// offers the interface only to the program its grant file names. Used by --locked alone.
class LockPermit {
public:
    // False: the compositor does not offer it to this program.
    bool bind();
    // After the layer surface exists, before its first buffer.
    void allow(wl_surface *surface);

private:
    kde_lockscreen_overlay_v1 *m_overlay = nullptr;
};

// Does the compositor offer layer-shell surfaces at all?
bool compositorHas(const char *interface);
