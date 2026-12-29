// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The engine of the native Cluster app's Machines page. It reads
// GET /api/cluster/workers and keeps a row for every machine, including one
// that is away. A size or a use figure the controller does not send is left
// out of the row. Nothing here adds, removes, or changes a machine.
#include <QJsonArray>
#include <QObject>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"
#include "taosqt/machines.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class ClusterMachines : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)
    Q_PROPERTY(bool loaded READ loaded NOTIFY stateChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QString errorKind READ errorKind NOTIFY stateChanged)
    Q_PROPERTY(int count READ count NOTIFY machinesChanged)
    Q_PROPERTY(QVariantList machines READ machines NOTIFY machinesChanged)
    Q_PROPERTY(QString selectedId READ selectedId NOTIFY selectionChanged)
    Q_PROPERTY(bool admin READ admin NOTIFY stateChanged)
    Q_PROPERTY(bool adding READ adding NOTIFY stateChanged)
    Q_PROPERTY(QString addError READ addError NOTIFY stateChanged)
    Q_PROPERTY(QString addNotice READ addNotice NOTIFY stateChanged)

public:
    explicit ClusterMachines(QObject *parent = nullptr);
    void setClientForTest(Taos::Client *c) { m_client = c; }

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_windowActive; }
    void setWindowActive(bool on);
    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    QString errorText() const { return m_errorText; }
    QString errorKind() const { return m_errorKind; }
    int count() const { return m_machines.size(); }
    QVariantList machines() const { return m_machines; }
    QString selectedId() const { return m_selected; }
    bool admin() const;
    bool adding() const { return m_adding; }
    QString addError() const { return m_addError; }
    QString addNotice() const { return m_addNotice; }

    Q_INVOKABLE QVariantMap machine(const QString &name) const;
    Q_INVOKABLE void select(const QString &name);
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void addWorker(const QString &url, const QString &code);
    Q_INVOKABLE void clearAddMessages();

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void windowActiveChanged();
    void stateChanged();
    void machinesChanged();
    void selectionChanged();
    void workerAdded();

private:
    Taos::Client *client() const;
    void loadList();
    void failList(const Taos::Error &e);
    void applyList(const QJsonArray &rows);
    void clearForNewPerson();

    QPointer<Taos::Client> m_client;
    QPointer<Taos::Session> m_session;
    bool m_running = false;
    bool m_windowActive = false;
    bool m_loaded = false;
    bool m_loading = false;
    bool m_adding = false;
    bool m_forbidden = false;
    QString m_errorText, m_errorKind, m_selected, m_addError, m_addNotice;
    QVariantList m_machines;
    QPointer<Taos::Machines> m_names; // the shared words for machines
    QJsonArray m_rows;                // the last list, to say again when a name changes
    int m_listGen = 0;
};

} // namespace Taos::Apps
