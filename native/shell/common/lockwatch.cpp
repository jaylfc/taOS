// SPDX-License-Identifier: AGPL-3.0-or-later
#include "lockwatch.h"

#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusServiceWatcher>

using namespace Qt::StringLiterals;

namespace Taos::Pairing {

namespace {
const auto kService = u"org.freedesktop.ScreenSaver"_s;
const auto kPath = u"/org/freedesktop/ScreenSaver"_s;
const auto kOldPath = u"/ScreenSaver"_s;
} // namespace

LockWatch::LockWatch(const QDBusConnection &bus, int retryMs, QObject *parent) : QObject(parent), m_bus(bus)
{
    m_retry.setSingleShot(true);
    m_retry.setInterval(retryMs);
    connect(&m_retry, &QTimer::timeout, this, &LockWatch::query);
}

void LockWatch::start()
{
    for (const QString &path : {kPath, kOldPath})
        m_bus.connect(kService, path, kService, u"ActiveChanged"_s, this, SLOT(onActiveChanged(bool)));
    auto *watcher = new QDBusServiceWatcher(kService, m_bus, QDBusServiceWatcher::WatchForOwnerChange, this);
    connect(watcher, &QDBusServiceWatcher::serviceOwnerChanged, this,
            [this](const QString &, const QString &, const QString &owner) {
                set(true); // whatever the old owner said no longer holds
                if (!owner.isEmpty())
                    query();
            });
    query();
}

void LockWatch::query()
{
    const quint64 mine = ++m_asked;
    auto *w = new QDBusPendingCallWatcher(
        m_bus.asyncCall(QDBusMessage::createMethodCall(kService, kPath, kService, u"GetActive"_s), 5000), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w, mine] {
        w->deleteLater();
        if (mine != m_asked)
            return; // a signal or a newer question overtook it
        const QDBusPendingReply<bool> reply = *w;
        if (reply.isError()) {
            set(true);
            m_retry.start();
            return;
        }
        set(reply.value());
    });
}

void LockWatch::onActiveChanged(bool active)
{
    ++m_asked;
    set(active);
}

void LockWatch::set(bool locked)
{
    if (locked == m_locked)
        return;
    m_locked = locked;
    Q_EMIT lockedChanged(locked);
}

} // namespace Taos::Pairing
