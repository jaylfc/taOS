// SPDX-License-Identifier: AGPL-3.0-or-later
#include "idlepage.h"

#include <QDBusConnectionInterface>
#include <QDBusInterface>
#include <QDBusPendingCall>
#include <QDBusPendingCallWatcher>
#include <QDBusReply>
#include <QJsonArray>
#include <QJsonDocument>

using namespace Qt::StringLiterals;

namespace TaosSettings {

// --- DbusIdleSource -----------------------------------------------------------------

DbusIdleSource::DbusIdleSource(const QDBusConnection &bus, QObject *parent)
    : IdleSource(parent), m_bus(bus),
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

QVariantMap DbusIdleSource::status(bool *ok)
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

void DbusIdleSource::refresh()
{
    // The daemon emits statusChanged on its own object; mirror it locally so the page
    // re-reads. The watcher already covers availability.
    emit statusChanged();
}

void DbusIdleSource::onServiceGone()
{
    m_available = false;
    emit availableChanged();
    emit statusChanged();
}

// --- IdleBlockerRow ----------------------------------------------------------------

QVariantMap IdleBlockerRow::fromJson(const QVariantMap &m)
{
    IdleBlockerRow r;
    r.id = m.value(u"id"_s).toString();
    r.appId = m.value(u"appId"_s).toString();
    r.appGroup = m.value(u"appGroup"_s).toString();
    r.title = m.value(u"title"_s).toString();
    r.kind = m.value(u"kind"_s).toString();
    r.sinceMs = m.value(u"since"_s).toLongLong();
    QVariantMap out;
    out.insert(u"id"_s, r.id);
    out.insert(u"appId"_s, r.appId);
    out.insert(u"appGroup"_s, r.appGroup);
    out.insert(u"title"_s, r.title);
    out.insert(u"kind"_s, r.kind);
    out.insert(u"since"_s, r.sinceMs);
    out.insert(u"ignored"_s, r.ignored);
    return out;
}

// --- IdlePage ---------------------------------------------------------------------

IdlePage::IdlePage(IdleSource *src, QObject *parent)
    : QObject(parent), m_src(src)
{
    connect(m_src, &IdleSource::statusChanged, this, [this] { read(); });
    connect(m_src, &IdleSource::availableChanged, this, [this] {
        const bool was = m_available;
        read();
        if (was != m_available)
            emit availableChanged();
    });
    read();
}

void IdlePage::reload()
{
    m_src->refresh();
    read();
}

void IdlePage::read()
{
    bool ok = false;
    const QVariantMap rep = m_src->status(&ok);
    m_available = ok;
    if (!ok) {
        const QString s = QStringLiteral("unavailable");
        if (m_state != s || !m_summary.isEmpty()) {
            m_state = s;
            m_summary.clear();
            m_idleState = QStringLiteral("unknown");
            m_blockers.clear();
            m_ignoredBlockers.clear();
            emit stateChanged();
        }
        return;
    }
    m_state = QStringLiteral("ready");
    m_summary = rep.value(u"summary"_s).toString();
    m_idleState = rep.value(u"idle"_s).toBool() ? QStringLiteral("idle") : QStringLiteral("awake");
    const QJsonArray bl = QJsonArray::fromVariantList(rep.value(u"blockers"_s).toList());
    const QJsonArray all = QJsonArray::fromVariantList(rep.value(u"allBlockers"_s).toList());
    QVariantList eff, ign;
    for (const QJsonValue &v : bl)
        eff.append(IdleBlockerRow::fromJson(v.toObject().toVariantMap()));
    // The ignored ones are the allBlockers minus the effective ones (matched by id).
    QSet<QString> effIds;
    for (const QVariant &v : eff)
        effIds.insert(v.toMap().value(u"id"_s).toString());
    for (const QJsonValue &v : all) {
        const QVariantMap m = v.toObject().toVariantMap();
        if (!effIds.contains(m.value(u"id"_s).toString())) {
            QVariantMap row = IdleBlockerRow::fromJson(m);
            row.insert(u"ignored"_s, true);
            ign.append(row);
        }
    }
    m_blockers = eff;
    m_ignoredBlockers = ign;
    const QVariantMap ig = rep.value(u"ignore"_s).toMap();
    m_appsAllowed = ig.value(u"appsAllowed"_s).toBool();
    const QVariantMap t = rep.value(u"timers"_s).toMap();
    m_lockAfterS = t.value(u"lockAfter"_s).toLongLong();
    m_screenOffAfterS = t.value(u"screenOffAfter"_s).toLongLong();
    emit stateChanged();
    emit appsAllowedChanged();
}

QVariantList IdlePage::ignoredApps() const
{
    bool ok = false;
    const QVariantMap rep = m_src->status(&ok);
    if (!ok)
        return {};
    return rep.value(u"ignore"_s).toMap().value(u"ignoredApps"_s).toList();
}

void IdlePage::setAppsAllowed(bool on)
{
    QDBusInterface iface(u"org.taos.IdleWatch"_s, u"/org/taos/IdleWatch"_s, u"org.taos.IdleWatch"_s,
                         QDBusConnection::sessionBus());
    if (iface.isValid())
        iface.call(u"setAppsAllowed"_s, on);
    m_appsAllowed = on;
    emit appsAllowedChanged();
    reload();
}

void IdlePage::ignoreApp(const QString &appKey)
{
    QDBusInterface iface(u"org.taos.IdleWatch"_s, u"/org/taos/IdleWatch"_s, u"org.taos.IdleWatch"_s,
                         QDBusConnection::sessionBus());
    if (iface.isValid())
        iface.call(u"ignoreApp"_s, appKey);
    reload();
}

void IdlePage::removeIgnoredApp(const QString &appKey)
{
    QDBusInterface iface(u"org.taos.IdleWatch"_s, u"/org/taos/IdleWatch"_s, u"org.taos.IdleWatch"_s,
                         QDBusConnection::sessionBus());
    if (iface.isValid())
        iface.call(u"removeIgnoredApp"_s, appKey);
    reload();
}

} // namespace TaosSettings