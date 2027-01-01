// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project's routines (scheduled tasks): list, toggle enabled, run now, delete. Every call goes through
// the app's client, so it follows the active controller. Routes are in tinyagentos/routes/routines.py:
// list_routines (GET), update_routine (PATCH enabled), trigger_routine (POST /trigger),
// delete_routine (DELETE). Only the project's owner and admins may manage routines (require_owner_or_admin).
#include <QHash>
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
    Q_PROPERTY(QVariantMap assigneeNames READ assigneeNames NOTIFY assigneeNamesChanged)
    /// The assignee names have come (or could not): an assignee with no name then reads "Unknown".
    Q_PROPERTY(bool assigneeNamesReady READ assigneeNamesReady NOTIFY assigneeNamesChanged)
    Q_PROPERTY(bool triggering READ triggering NOTIFY triggeringChanged)
    /// The routine whose Run now is on its way (empty when none): only that row shows busy.
    Q_PROPERTY(QString triggeringId READ triggeringId NOTIFY triggeringChanged)
    /// The one error text: a refused switch, run or delete. Cleared by clearActionError (Dismiss).
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    /// The card the last Run now made: {id, title}. Empty until then, and after clearLastRun or a project change.
    Q_PROPERTY(QVariantMap lastRunTask READ lastRunTask NOTIFY lastRunTaskChanged)
    /// The controller's base URL (for building webhook links).
    Q_PROPERTY(QString baseUrl READ baseUrl NOTIFY baseUrlChanged)
    /// The controller's own words for the last create refusal, shown beside the cron field.
    Q_PROPERTY(QString createError READ createError NOTIFY createErrorChanged)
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
    QString createError() const { return m_createError; }
    bool assigneeNamesReady() const { return m_assigneeNamesReady; }
    bool triggering() const { return m_triggering; }
    QString triggeringId() const { return m_triggeringId; }
    QString actionError() const { return m_actionError; }
    QVariantMap lastRunTask() const { return m_lastRunTask; }
    QString baseUrl() const { return m_baseUrl; }

    Q_INVOKABLE void refresh();
    /// Toggle the enabled flag of a routine.
    Q_INVOKABLE void toggleEnabled(const QString &routineId, bool enabled);
    /// Run a routine now (manual trigger).
    Q_INVOKABLE void runNow(const QString &routineId);
    /// Delete a routine after confirmation (the UI asks first).
    Q_INVOKABLE void deleteRoutine(const QString &routineId);
    Q_INVOKABLE void clearActionError();
    Q_INVOKABLE void clearLastRun();
    /// Create a routine: POST, then add it to the list. A refused create reports createError.
    Q_INVOKABLE void createRoutine(const QString &title, const QString &bodyTemplate,
                                   const QString &assigneeId, const QString &triggerKind,
                                   const QString &cronExpr);
    /// Edit a routine: PATCH with only the changed, non-empty fields. The trigger kind is locked.
    Q_INVOKABLE void updateRoutine(const QString &routineId, const QVariantMap &changes);
    /// Clear the create refusal shown beside the cron field (the person re-typed it).
    Q_INVOKABLE void clearCreateError();

Q_SIGNALS:
    void projectIdChanged();
    void stateChanged();
    void routinesChanged();
    void assigneeNamesChanged();
    void triggeringChanged();
    void actionErrorChanged();
    void createErrorChanged();
    /// A create was accepted: the routine (as the controller returned it).
    void routineCreated(const QVariantMap &routine);
    /// An edit was accepted: {id, ...changed fields}.
    void routineUpdated(const QVariantMap &routine);
    void lastRunTaskChanged();
    void baseUrlChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void setActionError(const QString &e);
    void setCreateError(const QString &e);
    void fetchRoutines(int gen, const std::function<void()> &landed = {});
    QVariantList buildRows(const QJsonArray &rows) const;
    void applyRoutines(const QJsonArray &rows, int gen);
    enum class Action { Run, Switch, Delete };
    static QString errorWords(const Taos::Error &e, Action action);
    void updateBaseUrl();

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    bool m_canManage = false;
    QVariantList m_routines;
    QVariantMap m_assigneeNames;
    bool m_assigneeNamesReady = false;
    bool m_triggering = false;
    QString m_triggeringId;
    QString m_actionError;
    QString m_createError;    ///< the controller's own words for the last create refusal
    QVariantMap m_lastRunTask;
    QString m_baseUrl;
    int m_gen = 0;   ///< bumped on every refresh and project switch: older replies are dropped
};

} // namespace Taos::ProjectsApp
