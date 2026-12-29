// SPDX-License-Identifier: AGPL-3.0-or-later
#include "menupairing.h"

namespace menupairing {

bool pair(QList<MenuRegistration> *registrations, const QList<WindowSeen> &windows, qint64 now, qint64 settle,
          qint64 together) {
    QList<MenuRegistration> &regs = *registrations;
    const auto taken = [&regs](const QString &uuid) {
        for (const MenuRegistration &r : regs)
            if (r.uuid == uuid) return true;
        return false;
    };
    bool changed = false;
    for (MenuRegistration &r : regs) {
        if (!r.uuid.isEmpty()) continue;
        QList<WindowSeen> free, near;
        int all = 0, mine = 0, waiting = 0;
        for (const WindowSeen &w : windows) {
            if (w.pid != r.pid) continue;
            ++all;
            if (!taken(w.uuid)) free.append(w);
        }
        for (const MenuRegistration &o : regs) {
            if (o.pid != r.pid) continue;
            ++mine;
            waiting += o.uuid.isEmpty();
        }
        for (const WindowSeen &w : std::as_const(free))
            if (qAbs(w.since - r.since) <= together) near.append(w);
        const bool only = all == 1 && mine == 1 && free.size() == 1;
        // One window, one menu, and the window appeared after the menu did: nothing to wait for.
        QString uuid = only && free.first().since >= r.since ? free.first().uuid : QString();
        if (uuid.isEmpty() && now - r.since >= settle && waiting == 1) {
            if (near.size() == 1) uuid = near.first().uuid;
            else if (free.size() == 1) uuid = free.first().uuid;
        }
        if (uuid.isEmpty()) continue;
        r.uuid = uuid;
        changed = true;
    }
    return changed;
}

}  // namespace menupairing
