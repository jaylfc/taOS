// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Who does the work, and what just happened, for the Overview tab. No UI.
// Claims and closes come from GET /api/projects/{id}/community/stats (the last 500 board events).
// The latest rows come from the activity route, limit 20. Names come from the project's members and the agent
// registry, the same way as on the Activity tab; the last good answer of each is kept.
// An answer is kept only for the project that asked, and nothing is asked while the card is inactive.
#include <QHash>
#include <QJsonArray>
#include <QPointer>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

#include "peoplenames.h"
#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class OverviewPeople : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    Q_PROPERTY(QString personId READ personId WRITE setPersonId NOTIFY personIdChanged) ///< reads "You"
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(bool wantPeople READ wantPeople WRITE setWantPeople NOTIFY wantPeopleChanged)
    Q_PROPERTY(bool wantRecent READ wantRecent WRITE setWantRecent NOTIFY wantRecentChanged)
    Q_PROPERTY(QString peopleState READ peopleState NOTIFY stateChanged)
    Q_PROPERTY(QString recentState READ recentState NOTIFY stateChanged)
    Q_PROPERTY(QString peopleError READ peopleError NOTIFY stateChanged)
    Q_PROPERTY(QString recentError READ recentError NOTIFY stateChanged)
    Q_PROPERTY(QString namesNote READ namesNote NOTIFY stateChanged)
    Q_PROPERTY(QVariantList people READ people NOTIFY peopleChanged)
    Q_PROPERTY(QVariantList recent READ recent NOTIFY recentChanged)
public:
    explicit OverviewPeople(QObject *parent = nullptr);
    static void registerTypes();
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString personId() const { return m_personId; }
    void setPersonId(const QString &id);
    bool active() const { return m_active; }
    void setActive(bool on);
    bool wantPeople() const { return m_wantPeople; }
    void setWantPeople(bool on);
    bool wantRecent() const { return m_wantRecent; }
    void setWantRecent(bool on);
    QString peopleState() const { return m_peopleState; }
    QString recentState() const { return m_recentState; }
    QString peopleError() const { return m_peopleError; }
    QString recentError() const { return m_recentError; }
    QString namesNote() const { return m_namesNote; }
    QVariantList people() const { return m_people; }
    QVariantList recent() const { return m_recent; }

    /// Ask again and keep what is on screen until the answer is there.
    Q_INVOKABLE void refresh();
    /// "Try again": a card showing an error goes back to loading, then asks.
    Q_INVOKABLE void retry();
    Q_INVOKABLE void setCardTitles(const QVariantMap &titles);

Q_SIGNALS:
    void projectIdChanged();
    void personIdChanged();
    void activeChanged();
    void wantPeopleChanged();
    void wantRecentChanged();
    void stateChanged();
    void peopleChanged();
    void recentChanged();
    void announcement(const QString &words);

private:
    Taos::Client *client() const;
    void clearShown();
    void fetchNames(int gen);
    void fetchStats(int gen);
    void fetchActivity(int gen);
    void publishPeople();
    void publishRecent();
    void setPeopleState(const QString &state, const QString &error);
    void setRecentState(const QString &state, const QString &error);
    void updateNamesNote();
    void namesAnswered();
    QString memberName(const QString &id) const;
    static bool refused(const Taos::Error &error);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_personId;
    bool m_active = false;
    bool m_wantPeople = false;
    bool m_wantRecent = false;
    QString m_peopleState = QStringLiteral("loading");
    QString m_recentState = QStringLiteral("loading");
    QString m_peopleError;   ///< what the card shows
    QString m_recentError;
    QString m_statsError;    ///< what the latest answer said
    QString m_activityError;
    QString m_namesNote;
    QString m_peopleOutcome;
    QString m_recentOutcome;
    QVariantList m_people;
    QVariantList m_recent;
    QJsonArray m_leaderboard;
    QJsonArray m_activity;
    QVariantMap m_titles;
    Activity::PeopleNames m_names;
    QJsonArray m_memberRows;     ///< the last good answers of this project
    QJsonArray m_registryRows;
    bool m_haveMembers = false;
    bool m_haveRegistry = false;
    bool m_namesDone = false;
    bool m_statsDone = false;
    bool m_activityDone = false;
    QTimer m_timer;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp
