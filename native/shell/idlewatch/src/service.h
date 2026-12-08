// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// org.taos.IdleWatch on the session bus: who is keeping the screen awake, the idle
// state, and the two person switches. The CLI (`taos-idle-watch status --json`) and
// the Settings page read the same BlockerList the daemon fills from the Wayland
// inhibitor feed (mock in tests, the KWin bridge in production) and logind.
#include <QDBusAbstractAdaptor>
#include <QDBusConnection>
#include <QDBusContext>
#include <QObject>
#include <QVariantList>
#include <QVariantMap>

#include "blockers.h"
#include "idlestate.h"
#include "logindsource.h"

namespace Taos::IdleWatch {

/// One inhibitor feed the daemon accepts: a list of rows {id, appId, appGroup,
/// title, since?}. The KWin bridge pushes these over D-Bus; the tests push a mock.
class InhibitorFeed : public QObject
{
    Q_OBJECT
public:
    explicit InhibitorFeed(BlockerList *list, QObject *parent = nullptr);
    /// Replace the Wayland inhibitor set with `rows` (the bridge's snapshot).
    void setInhibitors(const QVariantList &rows);

private:
    BlockerList *m_list;
};

class Service : public QObject, public QDBusContext
{
    Q_OBJECT
public:
    Service(BlockerList *list, IdleState *idle, LogindSource *logind, QObject *parent = nullptr);
    /// Registers the object and the well-known name. Returns false (with `error`)
    /// when the name is taken or there is no bus.
    bool start(const QDBusConnection &bus, QString *error);

    // D-Bus surface (read by the CLI, the Settings page, the bar indicator).
    QVariantMap status() const;          // the full report as a map
    QString statusJson() const;         // the same as JSON text
    QVariantList blockers() const;       // just the blocker rows
    QString idleState() const;          // awake / idle / unknown
    bool screenStaysOn() const;

    // The two person switches.
    void setAppsAllowed(bool allowed);
    bool appsAllowed() const;
    void ignoreApp(const QString &appKey);
    void removeIgnoredApp(const QString &appKey);
    QStringList ignoredApps() const;

    // The feed seam: the bridge pushes inhibitor snapshots here.
    void feedInhibitors(const QVariantList &rows);

Q_SIGNALS:
    void statusChanged();

private:
    BlockerList *m_list;
    IdleState *m_idle;
    LogindSource *m_logind;
};

class ServiceAdaptor : public QDBusAbstractAdaptor
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.taos.IdleWatch")
public:
    explicit ServiceAdaptor(Service *svc);
public Q_SLOTS:
    QVariantMap status();
    QString statusJson();
    QVariantList blockers();
    QString idleState();
    bool screenStaysOn();
    void setAppsAllowed(bool allowed);
    bool appsAllowed();
    void ignoreApp(const QString &appKey);
    void removeIgnoredApp(const QString &appKey);
    QStringList ignoredApps();
    void feedInhibitors(const QVariantList &rows);
Q_SIGNALS:
    void statusChanged();
private:
    Service *m_svc;
};

}  // namespace Taos::IdleWatch
