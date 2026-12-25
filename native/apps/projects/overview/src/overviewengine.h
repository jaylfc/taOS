// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The Overview tab's engine: the project header, the four count tiles and the "waiting for you" number. No UI.
// Counts for ready/in progress/done come from BoardEngine's properties (no extra request). Pending decisions come
// from /api/decisions?status=pending&project_id=. It never calls /community/snapshot.
#include <QHash>
#include <QJsonArray>
#include <QPointer>
#include <QTimer>
#include <QVariantList>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class OverviewEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QString name READ name NOTIFY projectChanged)
    Q_PROPERTY(QString description READ description NOTIFY projectChanged)
    Q_PROPERTY(QString lead READ lead NOTIFY projectChanged)
    // The lead's name from the agent registry; empty while it is not known.
    Q_PROPERTY(QString leadName READ leadName NOTIFY membersChanged)
    // The names were asked for and the answer came, whatever it was.
    Q_PROPERTY(bool namesKnown READ namesKnown NOTIFY membersChanged)
    Q_PROPERTY(double createdAt READ createdAt NOTIFY projectChanged)
    Q_PROPERTY(int waitingCount READ waitingCount NOTIFY countsChanged)
    Q_PROPERTY(bool waitingKnown READ waitingKnown NOTIFY countsChanged)
    Q_PROPERTY(QString countsError READ countsError NOTIFY countsChanged)
    Q_PROPERTY(double lastUpdated READ lastUpdated NOTIFY countsChanged)
    Q_PROPERTY(QVariantList members READ members NOTIFY membersChanged)
public:
    explicit OverviewEngine(QObject *parent = nullptr);
    static void registerTypes();
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    bool active() const { return m_active; }
    void setActive(bool on);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QString name() const { return m_name; }
    QString description() const { return m_description; }
    QString lead() const { return m_lead; }
    QString leadName() const { return m_names.value(m_lead); }
    bool namesKnown() const { return m_namesKnown; }
    double createdAt() const { return m_createdAt; }
    int waitingCount() const { return m_waiting; }
    bool waitingKnown() const { return m_waitingKnown; }
    QString countsError() const { return m_countsError; }
    double lastUpdated() const { return m_lastUpdated; }
    QVariantList members() const { return m_members; }

    Q_INVOKABLE void refresh();

Q_SIGNALS:
    void projectIdChanged();
    void activeChanged();
    void stateChanged();
    void projectChanged();
    void countsChanged();
    void membersChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void clearProject();
    void fetchProject(int gen);
    void fetchDecisions(int gen);
    void fetchMembers(int gen);
    void setCountsError();
    void applyMembers(const QJsonArray &rows);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    bool m_active = false;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QString m_name;
    QString m_description;
    QString m_lead;
    double m_createdAt = 0;
    int m_waiting = 0;
    bool m_waitingKnown = false;
    QString m_countsError;
    QString m_decisionsError;
    QString m_membersError;
    double m_lastUpdated = 0;
    QVariantList m_members;
    QHash<QString, QString> m_names;     // canonical id and handle to the shown name
    bool m_namesKnown = false;
    QTimer m_timer;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp
