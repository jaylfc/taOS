// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusServiceWatcher>
#include <QObject>
#include <QString>
#include <QVariantList>

// Idle (tsk-6q742s): the bar's read of org.taos.IdleWatch. Shows a coffee-cup indicator
// while something keeps the screen awake, with the owner-report line as its accessible
// name. Hidden when the daemon is not up or nothing blocks idle. The D-Bus client is
// behind `IdleFeed` so the model is testable without a live daemon.
class IdleFeed : public QObject
{
    Q_OBJECT
public:
    explicit IdleFeed(QObject *parent = nullptr) : QObject(parent) {}
    ~IdleFeed() override = default;
    /// The daemon's report map. `ok` false: no daemon / error.
    virtual QVariantMap status(bool *ok) = 0;
    virtual void refresh() = 0;
Q_SIGNALS:
    void statusChanged();
    void availableChanged();
};

/// Talks to org.taos.IdleWatch over the session bus. Degrades to "unavailable" when the
/// daemon is not up (the indicator hides, never crashes).
class DbusIdleFeed : public IdleFeed
{
    Q_OBJECT
public:
    explicit DbusIdleFeed(const QDBusConnection &bus, QObject *parent = nullptr);
    QVariantMap status(bool *ok) override;
    void refresh() override;
private:
    QDBusConnection m_bus;
    QDBusServiceWatcher m_watcher;
    bool m_available = false;
};

class Idle : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(bool screenStaysOn READ screenStaysOn NOTIFY changed)
    Q_PROPERTY(QString summary READ summary NOTIFY changed)
    Q_PROPERTY(QString idleState READ idleState NOTIFY changed)
    Q_PROPERTY(int blockerCount READ blockerCount NOTIFY changed)
    Q_PROPERTY(QString description READ description NOTIFY changed)
public:
    explicit Idle(IdleFeed *feed, QObject *parent = nullptr);
    bool available() const { return m_available; }
    bool screenStaysOn() const { return m_staysOn; }
    QString summary() const { return m_summary; }
    QString idleState() const { return m_idleState; }
    int blockerCount() const { return m_blockers.size(); }
    /// "Screen stays on: kept awake by ..." (the owner-report line) or "".
    QString description() const;

    Q_INVOKABLE void reload();
Q_SIGNALS:
    void changed();
private:
    void read();
    IdleFeed *m_feed;
    bool m_available = false;
    bool m_staysOn = false;
    QString m_summary, m_idleState = QStringLiteral("unknown");
    QVariantList m_blockers;
};