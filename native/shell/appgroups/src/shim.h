// SPDX-License-Identifier: AGPL-3.0-or-later
// The link shim: what the engine installs inside every app group so that xdg-open, sensible-browser, x-www-browser,
// `gio open` and $BROWSER hand a link to taOS instead of failing in a container that has no browser of its own.
// It is a bash script (bash is in every Debian and Ubuntu image, and it can open a TCP connection on its own, so the
// group needs no extra package). The container's end of the connection is a proxy device whose host end is the group's
// own unix socket: the host knows which group asked from the socket the connection came in on, never from what the
// app says. Plain data and text here; installing it is the engine's job (appgroups.cpp).
#pragma once
#include <QByteArray>
#include <QStringList>

namespace TaosAppGroups {

constexpr int kShimPort = 17690;                 // 127.0.0.1 inside a group; only the group can reach it
constexpr const char *kShimDevice = "taos-openurl";   // the proxy device's name in every group
constexpr const char *kInterimDevice = "openurl";     // the hand-made relay's device (replaced, see README)
constexpr const char *kShimMarker = "taos-shim";      // every file we write carries this word

// The script. One file, installed under every name in shimNames(); what it does depends on the name it was run as.
QByteArray shimScript();
// Names under /usr/local/bin that carry the script.
QStringList shimNames();
// /usr/share/applications/taos-open-url.desktop (the handler GLib and Chromium find through mimeapps.list)
QByteArray shimDesktopEntry();
// /etc/xdg/mimeapps.list for the group: http and https go to the handler above.
QByteArray shimMimeapps();
// /etc/profile.d/taos-browser.sh
QByteArray shimProfile();

} // namespace TaosAppGroups
