// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project's routines (scheduled tasks): list, toggle enabled, run now, delete. Every call goes through
// the app's client, so it follows the active controller. Routes are in tinyagentos/routes/routines.py:
// list_routines (GET), update_routine (PATCH enabled), trigger_routine (POST /trigger),
// delete_routine (DELETE). Only the project's owner and admins may manage routines (require_owner_or_admin).
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class RoutinesEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// loading | ready | notowner | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// The signed-in person is an admin or owns the project: toggles, run now and delete are offered.
    Q_PROPERTY(bool canManage READ canManage NOTIFY stateChanged)
    Q_PROPERTY(QVariantList routines READ routines NOTIFY routinesChanged)
    Q_PROPERTY(QVariantMap assigneeNames READ assigneeNames NOTIFY routinesChanged)
    Q_PROPERTY(bool triggering READ triggering NOTIFY triggeringChanged)
    Q_PROPERTY(QString triggerError READ triggerError NOTIFY triggerErrorChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    /// The controller's base URL (for building webhook links).
    Q_PROPERTY(QString baseUrl READ baseUrl NOTIFY baseUrlChanged)
public:
    explicit RoutinesEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; updateBaseUrl(); }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    bool canManage() const { return m_canManage; }
    QVariantList routines() const { return m_routines; }
    QVariantMap assigneeNames() const { return m_assigneeNames; }
    bool triggering() const { return m_triggering; }
    QString triggerError() const { return m_triggerError; }
    QString actionError() const { return m_actionError; }
    QString baseUrl() const { return m_baseUrl; }

    Q_INVOKABLE void refresh();
    /// Toggle the enabled flag of a routine.
    Q_INVOKABLE void toggleEnabled(const QString &routineId, bool enabled);
    /// Run a routine now (manual trigger).
    Q_INVOKABLE void runNow(const QString &routineId);
    /// Delete a routine after confirmation (the UI asks first).
    Q_INVOKABLE void deleteRoutine(const QString &routineId);
    Q_INVOKABLE void clearActionError();

Q_SIGNALS:
    void projectIdChanged();
    void stateChanged();
    void routinesChanged();
    void triggeringChanged();
    void triggerErrorChanged();
    void actionErrorChanged();
    void baseUrlChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void setActionError(const QString &e);
    void fetchRoutines(int gen, const std::function<void()> &landed = {});
    void applyRoutines(const QJsonArray &rows);
    static QString errorWords(const Taos::Error &e);
    void updateBaseUrl();

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    bool m_canManage = false;
    QVariantList m_routines;
    QVariantMap m_assigneeNames;
    bool m_triggering = false;
    QString m_triggerError;
    QString m_actionError;
    QString m_baseUrl;
    int m_gen = 0;   ///< bumped on every refresh and project switch: older replies are dropped
};

} // namespace Taos::ProjectsApp
