// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Settings > Power & display (tsk-6q742s): who is keeping the screen awake. Reads the
// org.taos.IdleWatch session service (the taos-idle-watch daemon) and renders the same
// report the CLI and the bar use. The D-Bus client is behind `IdleSource` so the page
// model is testable without a live daemon (the rig injects a fake).
#include <QAbstractListModel>
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusMessage>
#include <QDBusServiceWatcher>
#include <QJsonObject>
#include <QObject>
#include <QVariantList>
#include <QVariantMap>

namespace TaosSettings {

/// The seam the page model reads from. `DbusIdleSource` talks to the daemon; the test
/// rig injects a fake that pushes a status map directly.
class IdleSource : public QObject
{
    Q_OBJECT
public:
    explicit IdleSource(QObject *parent = nullptr) : QObject(parent) {}
    ~IdleSource() override = default;
    /// The full report (the daemon's statusJson shape). `ok` false: no daemon / error.
    virtual QVariantMap status(bool *ok) = 0;
    /// Push a change (the daemon's statusChanged). Fakes call this; D-Bus source wires it.
    virtual void refresh() = 0;
Q_SIGNALS:
    void statusChanged();
    void availableChanged();
};

/// Talks to org.taos.IdleWatch over the session bus. Degrades to "unavailable" when the
/// daemon is not up (the page then offers a retry, never a crash).
class DbusIdleSource : public IdleSource
{
    Q_OBJECT
public:
    explicit DbusIdleSource(const QDBusConnection &bus, QObject *parent = nullptr);
    QVariantMap status(bool *ok) override;
    void refresh() override;
    /// The daemon appeared or went away: re-read and announce.
    void onServiceGone();
private:
    QDBusConnection m_bus;
    QDBusServiceWatcher m_watcher;
    bool m_available = false;
};

/// One blocker row as the page shows it (from the daemon's blockers list).
struct IdleBlockerRow {
    QString id, appId, appGroup, title, kind;
    qint64 sinceMs = 0;
    bool ignored = false;
    static QVariantMap fromJson(const QVariantMap &m);
};

/// The page model: the report (state, summary, timers), the effective blocker list, the
/// ignored ones, and the two switches. Reads through `IdleSource`; re-reads on statusChanged.
class IdlePage : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool available READ available NOTIFY availableChanged)
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)            // ready | unavailable
    Q_PROPERTY(QString summary READ summary NOTIFY stateChanged)        // the owner-report line
    Q_PROPERTY(QString idleState READ idleState NOTIFY stateChanged)    // awake | idle | unknown
    Q_PROPERTY(QVariantList blockers READ blockers NOTIFY stateChanged) // effective (ignores applied)
    Q_PROPERTY(QVariantList ignoredBlockers READ ignoredBlockers NOTIFY stateChanged)
    Q_PROPERTY(QVariantList ignoredApps READ ignoredApps NOTIFY stateChanged)
    Q_PROPERTY(bool appsAllowed READ appsAllowed WRITE setAppsAllowed NOTIFY appsAllowedChanged)
    Q_PROPERTY(qint64 lockAfterSeconds READ lockAfterSeconds NOTIFY stateChanged)
    Q_PROPERTY(qint64 screenOffAfterSeconds READ screenOffAfterSeconds NOTIFY stateChanged)
public:
    explicit IdlePage(IdleSource *src, QObject *parent = nullptr);
    bool available() const { return m_available; }
    QString state() const { return m_state; }
    QString summary() const { return m_summary; }
    QString idleState() const { return m_idleState; }
    QVariantList blockers() const { return m_blockers; }
    QVariantList ignoredBlockers() const { return m_ignoredBlockers; }
    QVariantList ignoredApps() const;
    bool appsAllowed() const { return m_appsAllowed; }
    qint64 lockAfterSeconds() const { return m_lockAfterS; }
    qint64 screenOffAfterSeconds() const { return m_screenOffAfterS; }

    Q_INVOKABLE void reload();
    Q_INVOKABLE void setAppsAllowed(bool on);
    Q_INVOKABLE void ignoreApp(const QString &appKey);
    Q_INVOKABLE void removeIgnoredApp(const QString &appKey);
Q_SIGNALS:
    void stateChanged();
    void availableChanged();
    void appsAllowedChanged();
private:
    void read();
    IdleSource *m_src;
    bool m_available = false;
    QString m_state = QStringLiteral("unavailable"), m_summary, m_idleState = QStringLiteral("unknown");
    QVariantList m_blockers, m_ignoredBlockers;
    bool m_appsAllowed = true;
    qint64 m_lockAfterS = 0, m_screenOffAfterS = 0;
};

} // namespace TaosSettings