// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Engine for the "Offline model" page of the native Models app.
// Wraps GET/PUT /api/system/offline-model and POST /api/system/offline-model/accept-licence.
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <functional>

#include "taosqt/client.h"
#include "taosqt/machines.h"
#include "taosqt/session.h"

namespace Taos::Apps {

class OfflineModelEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Session *session READ session WRITE setSession NOTIFY sessionChanged)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool loaded READ loaded NOTIFY changed)
    Q_PROPERTY(bool loading READ loading NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(bool admin READ admin NOTIFY changed)
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(bool enabled READ enabled NOTIFY changed)
    Q_PROPERTY(bool modelRunning READ modelRunning NOTIFY changed)
    Q_PROPERTY(bool healthy READ healthy NOTIFY changed)
    Q_PROPERTY(QString modelName READ modelName NOTIFY changed)
    Q_PROPERTY(QString licence READ licence NOTIFY changed)
    Q_PROPERTY(QString licenceVersion READ licenceVersion NOTIFY changed)
    Q_PROPERTY(bool licenceAccepted READ licenceAccepted NOTIFY changed)
    Q_PROPERTY(bool needsLicence READ needsLicence NOTIFY changed)
    Q_PROPERTY(QString licenceNote READ licenceNote NOTIFY changed)
    Q_PROPERTY(QString performanceNote READ performanceNote NOTIFY changed)
    Q_PROPERTY(QString state READ state NOTIFY changed)
    Q_PROPERTY(int progress READ progress NOTIFY changed)
    Q_PROPERTY(QString sizeLabel READ sizeLabel NOTIFY changed)
    Q_PROPERTY(QString errorMessage READ errorMessage NOTIFY changed)
    Q_PROPERTY(QString errorDetails READ errorDetails NOTIFY changed)
    Q_PROPERTY(QString controllerName READ controllerName NOTIFY changed)

public:
    explicit OfflineModelEngine(QObject *parent = nullptr);

    Taos::Session *session() const { return m_session; }
    void setSession(Taos::Session *s);
    bool running() const { return m_running; }
    void setRunning(bool on);

    bool loaded() const { return m_loaded; }
    bool loading() const { return m_loading; }
    bool busy() const { return m_busy; }
    bool admin() const;
    bool available() const { return m_data.value(QStringLiteral("available")).toBool(); }
    bool enabled() const { return m_data.value(QStringLiteral("enabled")).toBool(); }
    bool modelRunning() const { return m_data.value(QStringLiteral("running")).toBool(); }
    bool healthy() const { return m_data.value(QStringLiteral("healthy")).toBool(); }
    QString modelName() const { return m_data.value(QStringLiteral("model")).toString(); }
    QString licence() const { return m_data.value(QStringLiteral("licence")).toString(); }
    QString licenceVersion() const { return m_data.value(QStringLiteral("licence_version")).toString(); }
    bool licenceAccepted() const { return m_data.value(QStringLiteral("licence_accepted")).toBool(); }
    bool needsLicence() const { return !licence().isEmpty() && !licenceAccepted(); }
    QString licenceNote() const { return m_data.value(QStringLiteral("licence_note")).toString(); }
    QString performanceNote() const { return m_data.value(QStringLiteral("performance_note")).toString(); }
    QString state() const { return m_data.value(QStringLiteral("state")).toString(QStringLiteral("idle")); }
    int progress() const;
    QString sizeLabel() const;
    QString errorMessage() const { return m_errorMessage; }
    QString errorDetails() const { return m_errorDetails; }
    QString controllerName() const;

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void acceptLicence();
    Q_INVOKABLE void setEnabled(bool on);

Q_SIGNALS:
    void sessionChanged();
    void runningChanged();
    void changed();

private:
    using Then = std::function<void(const Taos::Result &)>;

    Taos::Client *client() const;
    void forget();
    void on(Taos::Reply *reply, Then then);
    void syncPoll();

    QPointer<Taos::Session> m_session;
    QPointer<Taos::Machines> m_machines;
    bool m_running = false, m_loaded = false, m_loading = false, m_busy = false, m_forbidden = false;
    QJsonObject m_data;
    QString m_errorMessage, m_errorDetails;
    QTimer m_pollTimer;
    int m_gen = 0;
};

} // namespace Taos::Apps
