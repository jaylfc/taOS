// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Which window a registered menu belongs to. An application only says "this connection has a menu at this
// path"; the bus says which process the connection is, and the window list says which windows that process
// has. With one window and one menu there is nothing to decide. With several, a menu is matched to the window
// that appeared with it; when that is not certain it is matched to none, so that a command can never reach
// another window than the one it is drawn for.
#include <QList>
#include <QString>
#include <QStringList>

struct MenuRegistration {
    QString service, path;
    qint64 pid = 0;
    uint windowId = 0;  // 0: a taOS app (it takes its menu back when the bar stops showing it)
    qint64 since = 0;   // ms, monotonic
    QString uuid;       // the window it was matched to, empty while unknown
    // A taOS app's own menu (common/menu/menuexporter): it has a button in its window to fall back on. This one
    // line is all that tells taOS apps' menus from other programs'.
    bool ours() const { return path.startsWith(QLatin1String("/org/taos/AppMenu/")); }
};

struct WindowSeen {
    QString uuid;
    qint64 pid = 0;
    qint64 since = 0;  // ms, same clock
};

namespace menupairing {
// Matches registrations to windows in place. Registrations younger than `settle` ms are left for later: the
// window they belong to may not have appeared yet. Returns true when something changed.
bool pair(QList<MenuRegistration> *registrations, const QList<WindowSeen> &windows, qint64 now, qint64 settle = 400,
          qint64 together = 2000);
}  // namespace menupairing
