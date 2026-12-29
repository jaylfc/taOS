// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine of the dock's agents panel (qml/AgentsPanel.qml). It holds no list of its own: the agents and what can be
// done with them come from the native Agents app's engine (AgentDirectory), who works and who waits from the island's
// poll (DockMetrics). A session, and with it any request, exists only while the panel is open (or an action it sent is
// still being answered). Locked, unknown lock state or a focused full-screen window: nothing is shown or read.
#pragma once
#include <QDBusConnection>
#include <QElapsedTimer>
#include <QHash>
#include <QObject>
#include <QSet>
#include <QStringList>
#include <QVariantList>

#include "agentdirectory.h"
#include "lockwatch.h"
#include "taosqt/session.h"

class DockController;
class DockMetrics;

class AgentsPanel : public QObject {
    Q_OBJECT
    // "closed", "loading", "signedout", "unreachable", "forbidden", "error", "empty" or "ready"
    Q_PROPERTY(QString status READ status NOTIFY changed)
    Q_PROPERTY(QString notice READ notice NOTIFY changed)   // the plain sentence for that state ("" when all is well)
    Q_PROPERTY(QVariantList rows READ rows NOTIFY changed)
    Q_PROPERTY(bool canMessage READ canMessage NOTIFY changed)
public:
    static constexpr int kSettleMs = 400;   // no action right after the lines moved under the pointer
    static constexpr int kNowMax = 10;      // working agents whose last step is asked for

    AgentsPanel(DockController *dock, DockMetrics *metrics, const QDBusConnection &bus, QObject *parent = nullptr);
    ~AgentsPanel() override;

    bool canOpen() const;   // unlocked for certain and no full-screen window in front
    QString status() const { return m_status; }
    QString notice() const { return m_notice; }
    QVariantList rows() const { return m_rows; }
    bool canMessage() const { return m_dir && m_dir->canMessage(); }

    Q_INVOKABLE void opened();   // one per panel on screen
    Q_INVOKABLE void closed();
    Q_INVOKABLE void act(const QString &name, const QString &action);   // "stop" only asks; confirmStop sends it
    Q_INVOKABLE void confirmStop(const QString &name);
    Q_INVOKABLE void cancelStop();
    Q_INVOKABLE void message(const QString &name);
    Q_INVOKABLE void openAgent(const QString &name);
    Q_INVOKABLE void openApp();
    Q_INVOKABLE void retry();

signals:
    void changed();
    void refused(const QString &text);   // for a screen reader

private:
    void create();
    void drop();                  // forget everything shown; the engine goes once no action is in flight
    void release();
    void rebuild();
    void publish(const QString &status, const QString &notice, const QVariantList &rows);
    void askNow(const QString &name);
    void polled();
    void leaveIfNotAllowed();
    bool listed(const QString &name, const QString &action) const;
    void send(const QString &name, const QString &action);

    DockController *m_dock;
    DockMetrics *m_metrics;
    Taos::Pairing::LockWatch m_lock;
    Taos::Session *m_session = nullptr;
    Taos::Apps::AgentDirectory *m_dir = nullptr;
    int m_views = 0;
    QSet<QString> m_inFlight, m_nowAsked;
    QHash<QString, QString> m_now;   // agent name -> kind of its last recorded step
    QString m_confirm, m_status = QStringLiteral("closed"), m_notice;
    QVariantList m_rows;
    QStringList m_order;
    QElapsedTimer m_moved;
};
