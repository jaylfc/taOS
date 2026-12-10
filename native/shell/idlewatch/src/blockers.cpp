// SPDX-License-Identifier: AGPL-3.0-or-later
#include "blockers.h"

#include <QJsonDocument>

namespace Taos::IdleWatch {

namespace {
/// The lower-case app key the ignore list and the feed agree on: trimmed, lower,
/// ".desktop" optional.
QString appKeyOf(const QString &appId)
{
    QString k = appId.trimmed().toLower();
    if (k.endsWith(QStringLiteral(".desktop")))
        k.chop(QStringLiteral(".desktop").size());
    return k;
}
}  // namespace

QString kindName(BlockerKind k)
{
    switch (k) {
    case BlockerKind::WaylandInhibitor: return QStringLiteral("wayland-inhibitor");
    case BlockerKind::LogindInhibitor: return QStringLiteral("logind-inhibitor");
    case BlockerKind::SyntheticInput: return QStringLiteral("synthetic-input");
    }
    return QStringLiteral("unknown");
}

QVariantMap kindMap(BlockerKind k)
{
    QVariantMap m;
    m.insert(QStringLiteral("kind"), kindName(k));
    return m;
}

QVariantMap Blocker::toJson() const
{
    QVariantMap m;
    m.insert(QStringLiteral("id"), id);
    m.insert(QStringLiteral("appId"), appId);
    m.insert(QStringLiteral("appGroup"), appGroup);
    m.insert(QStringLiteral("title"), title);
    m.insert(QStringLiteral("kind"), kindName(kind));
    if (sinceMs > 0)
        m.insert(QStringLiteral("since"), sinceMs);
    return m;
}

bool IgnoreSettings::isIgnored(const QString &appId) const
{
    const QString key = appKeyOf(appId);
    for (const QString &k : ignoredApps)
        if (k == key)
            return true;
    return false;
}

QJsonObject IgnoreSettings::toJson() const
{
    QJsonObject o;
    o.insert(QStringLiteral("appsAllowed"), appsAllowed);
    QJsonArray arr;
    for (const QString &k : ignoredApps)
        arr.append(k);
    o.insert(QStringLiteral("ignoredApps"), arr);
    return o;
}

IgnoreSettings IgnoreSettings::fromJson(const QJsonObject &o)
{
    IgnoreSettings s;
    s.appsAllowed = o.value(QStringLiteral("appsAllowed")).toBool(true);
    const QJsonArray arr = o.value(QStringLiteral("ignoredApps")).toArray();
    for (const QJsonValue &v : arr) {
        const QString k = v.toString().trimmed().toLower();
        if (!k.isEmpty() && !s.ignoredApps.contains(k))
            s.ignoredApps.append(k);
    }
    return s;
}

BlockerList::BlockerList(QObject *parent) : QObject(parent) {}

void BlockerList::setWaylandInhibitors(QVariantList inhibitors)
{
    m_wayland = std::move(inhibitors);
    m_lastRefreshMs = QDateTime::currentMSecsSinceEpoch();
    emit blockersChanged();
}

void BlockerList::setLogindInhibitors(QVariantList inhibitors)
{
    m_logind = std::move(inhibitors);
    m_lastRefreshMs = QDateTime::currentMSecsSinceEpoch();
    emit blockersChanged();
}

void BlockerList::setSyntheticInputs(QVariantList inputs)
{
    m_synthetic = std::move(inputs);
    m_lastRefreshMs = QDateTime::currentMSecsSinceEpoch();
    emit blockersChanged();
}

QVariantList BlockerList::renderBlockers(bool applyIgnores) const
{
    QVariantList out;
    // Wayland inhibitors: each row is {id, appId, appGroup, title, since?}.
    // The master switch ("Allow apps to keep the screen on") and the per-app ignore
    // list gate THESE app inhibitors only; logind inhibitors are system-level and
    // always block (they are not app-ignorable).
    const bool appsGated = applyIgnores && !m_ignore.appsAllowed;
    for (const QVariant &v : m_wayland) {
        const QVariantMap row = v.toMap();
        const QString appId = row.value(QStringLiteral("appId")).toString();
        if (appsGated)
            continue;  // master off: app inhibitors do not block
        if (applyIgnores && m_ignore.isIgnored(appId))
            continue;
        Blocker b;
        b.id = row.value(QStringLiteral("id")).toString();
        b.appId = appId;
        b.appGroup = row.value(QStringLiteral("appGroup")).toString();
        b.title = row.value(QStringLiteral("title")).toString();
        b.kind = BlockerKind::WaylandInhibitor;
        b.sinceMs = row.value(QStringLiteral("since")).toLongLong();
        out.append(b.toJson());
    }
    // logind inhibitors: rows {id, who, what, why, since?}. Not ignorable per-app.
    for (const QVariant &v : m_logind) {
        const QVariantMap row = v.toMap();
        Blocker b;
        b.id = row.value(QStringLiteral("id")).toString();
        b.appId = row.value(QStringLiteral("appId")).toString();
        b.appGroup = row.value(QStringLiteral("appGroup")).toString();
        b.title = row.value(QStringLiteral("title")).toString();
        b.kind = BlockerKind::LogindInhibitor;
        b.sinceMs = row.value(QStringLiteral("since")).toLongLong();
        out.append(b.toJson());
    }
    // synthetic inputs: rows {id, title, since?}. Not ignorable per-app.
    for (const QVariant &v : m_synthetic) {
        const QVariantMap row = v.toMap();
        Blocker b;
        b.id = row.value(QStringLiteral("id")).toString();
        b.appId = row.value(QStringLiteral("appId")).toString();
        b.appGroup = row.value(QStringLiteral("appGroup")).toString();
        b.title = row.value(QStringLiteral("title")).toString();
        b.kind = BlockerKind::SyntheticInput;
        b.sinceMs = row.value(QStringLiteral("since")).toLongLong();
        out.append(b.toJson());
    }
    return out;
}

QVariantList BlockerList::blockers() const { return renderBlockers(true); }
QVariantList BlockerList::allBlockers() const { return renderBlockers(false); }

QString BlockerList::staysOnSummary() const
{
    const QVariantList bs = blockers();
    if (bs.isEmpty())
        return QStringLiteral("Screen can sleep.");
    const QVariantMap first = bs.first().toMap();
    const QString app = first.value(QStringLiteral("appGroup")).toString();
    const QString title = first.value(QStringLiteral("title")).toString();
    QString who = app.isEmpty() ? title : app;
    if (!app.isEmpty() && !title.isEmpty())
        who += QStringLiteral(" ") + title;
    return QStringLiteral("Screen stays on: kept awake by ") + who;
}

QString BlockerList::overnightReportLine(const QVariantList &effectiveBlockers, bool wentIdle)
{
    // The daily health check (card item 4): the session never went idle overnight
    // because something held an inhibitor. Report WHO in the owner-report wording.
    if (wentIdle || effectiveBlockers.isEmpty())
        return QString();
    const QVariantMap first = effectiveBlockers.first().toMap();
    const QString app = first.value(QStringLiteral("appGroup")).toString();
    const QString title = first.value(QStringLiteral("title")).toString();
    QString who = app.isEmpty() ? title : app;
    if (!app.isEmpty() && !title.isEmpty())
        who += QStringLiteral(" ") + title;
    if (who.isEmpty())
        who = QStringLiteral("an unidentified inhibitor");
    return QStringLiteral("screen did not sleep last night: kept awake by ") + who;
}

QJsonObject BlockerList::reportJson() const
{
    QJsonObject o;
    o.insert(QStringLiteral("idle"), m_idle);
    o.insert(QStringLiteral("screenStaysOn"), screenStaysOn());
    o.insert(QStringLiteral("summary"), staysOnSummary());
    QJsonObject t;
    t.insert(QStringLiteral("lockAfter"), m_lockAfterS);
    t.insert(QStringLiteral("screenOffAfter"), m_screenOffAfterS);
    o.insert(QStringLiteral("timers"), t);
    QJsonArray bl, all;
    for (const QVariant &v : blockers()) bl.append(QJsonObject::fromVariantMap(v.toMap()));
    for (const QVariant &v : allBlockers()) all.append(QJsonObject::fromVariantMap(v.toMap()));
    o.insert(QStringLiteral("blockers"), bl);
    o.insert(QStringLiteral("allBlockers"), all);
    o.insert(QStringLiteral("ignore"), QJsonObject::fromVariantMap(m_ignore.toJson().toVariantMap()));
    o.insert(QStringLiteral("lastRefresh"), m_lastRefreshMs);
    return o;
}

void BlockerList::setAppsAllowed(bool on)
{
    if (m_ignore.appsAllowed == on)
        return;
    m_ignore.appsAllowed = on;
    emit ignoreSettingsChanged();
    emit blockersChanged();
}

bool BlockerList::setAppIgnored(const QString &appId, bool ignored)
{
    const QString key = appKeyOf(appId);
    if (key.isEmpty())
        return false;
    const bool had = m_ignore.ignoredApps.contains(key);
    if (ignored && !had)
        m_ignore.ignoredApps.append(key);
    else if (!ignored && had)
        m_ignore.ignoredApps.removeAll(key);
    else
        return true;  // no change
    emit ignoreSettingsChanged();
    emit blockersChanged();
    return true;
}

void BlockerList::setIdle(bool idle)
{
    if (m_idle == idle)
        return;
    m_idle = idle;
    emit idleChanged();
}

void BlockerList::setTimers(qint64 lockAfterS, qint64 screenOffAfterS)
{
    if (m_lockAfterS == lockAfterS && m_screenOffAfterS == screenOffAfterS)
        return;
    m_lockAfterS = lockAfterS;
    m_screenOffAfterS = screenOffAfterS;
    emit timersChanged();
}

}  // namespace Taos::IdleWatch
