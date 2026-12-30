// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Is the desktop locked? KWin answers org.freedesktop.ScreenSaver on the session bus. Fails closed: until
// there is an answer, and whenever there is none, the desktop counts as locked. It counts as locked from the
// moment a lock begins (org.kde.screensaver AboutToLock): until the lock stands GetActive still says no.
#include <QDBusConnection>
#include <QObject>
#include <QTimer>

namespace Taos::Pairing {

class LockWatch : public QObject
{
    Q_OBJECT
public:
    explicit LockWatch(const QDBusConnection &bus, int retryMs = 5000, QObject *parent = nullptr);
    void start();
    bool locked() const { return m_locked; }
Q_SIGNALS:
    void lockedChanged(bool locked);

private Q_SLOTS:
    void onActiveChanged(bool active);
    void onAboutToLock();

private:
    void query();
    void set(bool locked);

    QDBusConnection m_bus;
    QTimer m_retry;
    QTimer m_locking;   // a lock that never stands sends no ActiveChanged: ask again after this
    bool m_locked = true;
    quint64 m_asked = 0;
};

} // namespace Taos::Pairing
