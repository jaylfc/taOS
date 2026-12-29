// SPDX-License-Identifier: AGPL-3.0-or-later
#include "appmenucontroller.h"

AppMenuController::AppMenuController(WindowTracker *windows, QObject *parent) : QObject(parent), m_windows(windows) {
    connect(windows, &WindowTracker::changed, this, &AppMenuController::update);
}

void AppMenuController::update() {
    const QString name = nameNow();
    if (name == m_appName) return;
    m_appName = name;
    emit changed();
}

QString AppMenuController::nameNow() const {
    // Locked, lock state unknown, or no window list: nothing at all.
    if (m_locked() || !m_windows->known()) return {};
    const auto w = m_windows->focused();
    if (!w) return tr("Desktop");
    if (w->isPrivate) return {};
    return appinfo::lookup(w->appId, w->resClass).name;
}
