// SPDX-License-Identifier: AGPL-3.0-or-later
#include "idle.h"

#include <QDBusConnectionInterface>
#include <QDBusInterface>
#include <QDBusReply>

using namespace Qt::StringLiterals;

// --- DbusIdleFeed ---------------------------------------------------------------------

DbusIdleFeed::DbusIdleFeed(const QDBusConnection &bus, QObject *parent)
    : IdleFeed(parent), m_bus(bus),
      m_watcher(u"org.taos.IdleWatch"_s, bus, QDBusServiceWatcher::WatchForOwnerChange)
{
    connect(&m_watcher, &QDBusServiceWatcher::serviceRegistered, this, [this] {
        m_available = true;
        emit availableChanged();
        emit statusChanged();
    });
    connect(&m_watcher, &QDBusServiceWatcher::serviceUnregistered, this, [this] {
        m_available = false;
        emit availableChanged();
        emit statusChanged();
    });
    m_available = m_bus.interface()->isServiceRegistered(u"org.taos.IdleWatch"_s).value();
}

QVariantMap DbusIdleFeed::status(bool *ok)
{
    if (ok)
        *ok = false;
    if (!m_bus.isConnected())
        return {};
    QDBusInterface iface(u"org.taos.IdleWatch"_s, u"/org/taos/IdleWatch"_s, u"org.taos.IdleWatch"_s, m_bus);
    if (!iface.isValid())
        return {};
    const QDBusReply<QVariantMap> reply = iface.call(u"status"_s);
    if (!reply.isValid())
        return {};
    if (ok)
        *ok = true;
    return reply.value();
}

void DbusIdleFeed::refresh()
{
    emit statusChanged();
}

// --- Idle -------------------------------------------------------------------------------

Idle::Idle(IdleFeed *feed, QObject *parent)
    : QObject(parent), m_feed(feed)
{
    connect(m_feed, &IdleFeed::statusChanged, this, [this] { read(); });
    connect(m_feed, &IdleFeed::availableChanged, this, [this] { read(); });
    read();
}

void Idle::read()
{
    bool ok = false;
    const QVariantMap rep = m_feed->status(&ok);
    const bool wasAvailable = m_available;
    m_available = ok;
    if (!ok) {
        m_staysOn = false;
        m_summary.clear();
        m_idleState = QStringLiteral("unknown");
        m_blockers.clear();
        emit changed();
        if (wasAvailable != m_available)
            emit changed();
        return;
    }
    m_staysOn = rep.value(u"screenStaysOn"_s).toBool();
    m_summary = rep.value(u"summary"_s).toString();
    m_idleState = rep.value(u"idle"_s).toBool() ? QStringLiteral("idle") : QStringLiteral("awake");
    m_blockers = rep.value(u"blockers"_s).toList();
    emit changed();
}

QString Idle::description() const
{
    if (!m_available || m_blockers.isEmpty())
        return QString();
    return m_summary.isEmpty() ? tr("Something is keeping the screen awake") : m_summary;
}

void Idle::reload()
{
    m_feed->refresh();
    read();
}