// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <functional>
#include <QNetworkAccessManager>
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

class QNetworkReply;

// What the board shows from the controller: agents, cluster devices, pending decisions, notifications and
// the backup schedule. Credentials are the shared desktop session file ($XDG_RUNTIME_DIR/taos/session, the
// reader taos-notifyd uses), read afresh for every request. Live without polling storms: one SSE connection
// (/api/events/stream) nudges a coalesced refetch; agents and workers also refresh every 30 s while active.
class ControllerFeed : public QObject {
    Q_OBJECT
    Q_PROPERTY(int state READ state NOTIFY stateChanged)               // State
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(bool live READ live NOTIFY stateChanged)                // the event stream is open
    Q_PROPERTY(QVariantList agents READ agents NOTIFY agentsChanged)
    Q_PROPERTY(QVariantList workers READ workers NOTIFY workersChanged)
    Q_PROPERTY(QVariantList decisions READ decisions NOTIFY attentionChanged)
    Q_PROPERTY(QVariantList notifications READ notifications NOTIFY attentionChanged)
    Q_PROPERTY(int unreadCount READ unreadCount NOTIFY attentionChanged)
    Q_PROPERTY(QVariantMap backup READ backup NOTIFY backupChanged)
    Q_PROPERTY(bool loaded READ loaded NOTIFY stateChanged)
public:
    enum State { Loading, Ready, SignedOut, Unreachable };
    Q_ENUM(State)
    explicit ControllerFeed(const QString &runtimeDir, const QString &hostname, QObject *parent = nullptr);
    void setActive(bool on);
    int state() const { return m_state; }
    QString errorText() const { return m_error; }
    bool live() const { return m_live; }
    bool loaded() const { return m_loaded; }
    QVariantList agents() const { return m_agents; }
    QVariantList workers() const { return m_workers; }
    QVariantList decisions() const { return m_decisions; }
    QVariantList notifications() const { return m_notifications; }
    int unreadCount() const { return m_unread; }
    QVariantMap backup() const { return m_backup; }
    // GPU names the controller knows for this computer, by PCI address (for Gpus::setNames).
    QHash<QString, QString> ownGpuNames() const { return m_gpuNames; }

    // Pure shaping of the controller's answers (tested on fixtures).
    static QVariantList shapeAgents(const QVariant &json);
    static QVariantList shapeWorkers(const QVariant &json, const QString &hostname, double now, QHash<QString, QString> *gpuNames,
                                     const QVariantMap &who = {});
    static QVariantList shapeDecisions(const QVariant &json);
    // Only unread notifications meant for the person (see forPerson); *unread counts those.
    static QVariantList shapeNotifications(const QVariant &json, int *unread);
    // A notification for the person: warnings and failures, and the kinds that ask something of them (grants,
    // direct messages, decisions, backup, updates, security). Fleet activity (project tasks, agent runs) is not:
    // it belongs in Activity.
    static bool forPerson(const QVariantMap &notification);
    // Which refetch a stream event's type asks for. The stream carries every event of the controller (project
    // tasks, chat, ...), many a second: only these few change what the board shows.
    enum class Refetch { None, Attention, All };
    static Refetch refetchFor(const QString &type);
    // Takes answers as the controller would send them (the offscreen renderer and tests use this).
    void adopt(const QVariant &agents, const QVariant &workers, const QVariant &decisions, const QVariant &notifications,
               const QVariant &backup, double now, const QVariantMap &who = {});
public slots:
    void refreshAll();
    void refreshAttention();
    void refreshBackup();
signals:
    void stateChanged();
    void agentsChanged();
    void workersChanged();
    void attentionChanged();
    void backupChanged();
private:
    using Handler = std::function<void(const QVariant &)>;
    void get(const QString &path, Handler ok, bool optional = false);
    void openStream();
    void closeStream();
    void setState(State s, const QString &err = QString());
    QString m_runtimeDir, m_host;
    QVariantMap m_who;   // GET /api/cluster/this-computer
    QNetworkAccessManager m_net;
    QTimer m_slow, m_backupTimer, m_nudge, m_nudgeAll, m_retry;
    QPointer<QNetworkReply> m_stream;
    QByteArray m_streamBuf;
    int m_retryStep = 0;
    bool m_active = false, m_live = false, m_loaded = false;
    State m_state = Loading;
    QString m_error;
    QVariantList m_agents, m_workers, m_decisions, m_notifications;
    QVariantMap m_backup;
    int m_unread = 0;
    QHash<QString, QString> m_gpuNames;
};
