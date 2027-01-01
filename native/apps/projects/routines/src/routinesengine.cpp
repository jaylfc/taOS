// SPDX-License-Identifier: AGPL-3.0-or-later
#include "routinesengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {

QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

// The QML form passes camelCase field names; the routes (and the controller) take snake_case.
QString wireKey(const QString &k)
{
    if (k == u"bodyTemplate"_s) return u"body_template"_s;
    if (k == u"assigneeId"_s) return u"assignee_id"_s;
    if (k == u"cronExpr"_s) return u"cron_expr"_s;
    if (k == u"triggerKind"_s) return u"trigger_kind"_s;
    return k;
}

} // namespace

// A failed Run now, switch or delete, in plain words. The controller's own text ("conflict",
// "not found") is never shown. The routes answer 404 both for a routine that is gone and for a
// project the person does not own, so no sentence names a reason the answer does not tell.
QString RoutinesEngine::errorWords(const Taos::Error &e, Action action)
{
    if (e.kind() == Taos::Error::Network)
        return tr("No answer from your home device. Check the connection and try again.");
    if (e.kind() == Taos::Error::Unauthenticated)
        return tr("Please sign in again.");
    switch (action) {
    case Action::Run: return tr("Could not run this routine. Try again in a moment.");
    case Action::Switch: return tr("Could not change this routine. Try again in a moment.");
    case Action::Delete: return tr("Could not delete this routine. Try again in a moment.");
    }
    return tr("Try again in a moment.");
}

RoutinesEngine::RoutinesEngine(QObject *parent) : QObject(parent)
{
    updateBaseUrl();
}

void RoutinesEngine::registerTypes() { qmlRegisterType<RoutinesEngine>("Taos.Projects", 1, 0, "RoutinesEngine"); }

Taos::Client *RoutinesEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void RoutinesEngine::updateBaseUrl()
{
    QString newUrl = client() ? client()->baseUrl() : QString();
    if (newUrl != m_baseUrl) {
        m_baseUrl = newUrl;
        Q_EMIT baseUrlChanged();
    }
}

void RoutinesEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    m_routines.clear();
    m_assigneeNames.clear();
    m_assigneeNamesReady = false;
    m_triggering = false;
    m_triggeringId.clear();
    m_actionError.clear();
    m_lastRunTask.clear();
    Q_EMIT projectIdChanged();
    Q_EMIT routinesChanged();
    Q_EMIT assigneeNamesChanged();
    Q_EMIT triggeringChanged();
    Q_EMIT actionErrorChanged();
    Q_EMIT lastRunTaskChanged();
    setState(u"loading"_s);
}

void RoutinesEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void RoutinesEngine::setActionError(const QString &e)
{
    if (e == m_actionError)
        return;
    m_actionError = e;
    Q_EMIT actionErrorChanged();
}

void RoutinesEngine::setCreateError(const QString &e)
{
    if (e == m_createError)
        return;
    m_createError = e;
    Q_EMIT createErrorChanged();
}

void RoutinesEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_routines.isEmpty())
        setState(u"loading"_s);
    // Who is asking and who owns the project decide what the panel offers (the routes' own gate:
    // require_owner_or_admin). Both answers are needed before anything else is asked.
    struct Who { int left = 2; QJsonObject me, project; Taos::Error err; };
    auto who = std::make_shared<Who>();
    auto done = [this, gen, who] {
        if (--who->left > 0 || gen != m_gen)
            return;
        if (who->err.isError()) {
            m_canManage = false;
            if (who->err.kind() == Taos::Error::Forbidden || who->err.kind() == Taos::Error::NotFound)
                setState(u"notowner"_s);
            else
                setState(u"error"_s, who->err.userMessage());
            return;
        }
        const QString me = who->me.value(u"id"_s).toString();
        m_canManage = who->me.value(u"is_admin"_s).toBool() || (!me.isEmpty() && who->project.value(u"user_id"_s).toString() == me);
        if (!m_canManage) {
            m_routines.clear();
            Q_EMIT routinesChanged();
            setState(u"notowner"_s);
            return;
        }
        fetchRoutines(gen, [this, gen] {
            if (gen == m_gen && m_state == u"loading"_s)
                setState(u"ready"_s);
        });
    };
    client()->http(u"GET"_s, u"/auth/me"_s)->then(this, [who, done](const Taos::Result &r) {
        if (r.ok()) {
            const QJsonObject o = r.value.toObject();
            who->me = o.contains(u"user"_s) ? o.value(u"user"_s).toObject() : o;
        } else {
            who->err = r.error;
        }
        done();
    });
    // the raw row: the typed projects.get drops user_id, the owner the gate is about
    client()->http(u"GET"_s, u"/api/projects/%1"_s.arg(enc(m_projectId)))->then(this, [who, done](const Taos::Result &r) {
        if (r.ok())
            who->project = r.value.toObject();
        else if (!who->err.isError())
            who->err = r.error;
        done();
    });
}

void RoutinesEngine::fetchRoutines(int gen, const std::function<void()> &landed)
{
    client()->http(u"GET"_s, u"/api/projects/%1/routines"_s.arg(enc(m_projectId)))->then(this, [this, gen, landed](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound) {
                m_canManage = false;
                setState(u"notowner"_s);
            } else {
                setState(u"error"_s, r.error.userMessage());
            }
            return;
        }
        const QJsonArray rows = r.value.toObject().value(u"items"_s).toArray();
        applyRoutines(rows, gen);
        if (landed)
            landed();
    });
}

// One routine row for the list. The assignee names are not in the row: the row reads them from
// assigneeNames, so filling them in does not rebuild the rows (and lose a half-done delete or the focus).
QVariantList RoutinesEngine::buildRows(const QJsonArray &rows) const
{
    QVariantList out;
    for (const QJsonValue &v : rows) {
        const QJsonObject r = v.toObject();
        QVariantMap row;
        row.insert(u"id"_s, r.value(u"id"_s).toString());
        row.insert(u"title"_s, r.value(u"title"_s).toString());
        row.insert(u"bodyTemplate"_s, r.value(u"body_template"_s).toString());
        row.insert(u"assigneeId"_s, r.value(u"assignee_id"_s).toString());
        row.insert(u"triggerKind"_s, r.value(u"trigger_kind"_s).toString());
        row.insert(u"cronExpr"_s, r.value(u"cron_expr"_s).toString());
        row.insert(u"webhookToken"_s, r.value(u"webhook_token"_s).toString());
        row.insert(u"enabled"_s, r.value(u"enabled"_s).toBool());
        row.insert(u"lastFired"_s, r.value(u"last_fired"_s).toDouble());
        row.insert(u"nextFire"_s, r.value(u"next_fire"_s).toDouble());
        row.insert(u"createdBy"_s, r.value(u"created_by"_s).toString());
        row.insert(u"createdAt"_s, r.value(u"created_at"_s).toDouble());
        row.insert(u"updatedAt"_s, r.value(u"updated_at"_s).toDouble());
        out << row;
    }
    return out;
}

void RoutinesEngine::applyRoutines(const QJsonArray &rows, int gen)
{
    bool anyAssignee = false;
    for (const QJsonValue &v : rows)
        anyAssignee = anyAssignee || !v.toObject().value(u"assignee_id"_s).toString().isEmpty();
    // The rows show at once; the names are filled in when the registry answers.
    m_routines = buildRows(rows);
    Q_EMIT routinesChanged();
    if (!anyAssignee) {
        m_assigneeNamesReady = true;
        Q_EMIT assigneeNamesChanged();
        return;
    }
    const QString project = m_projectId;
    client()->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, rows, gen, project](const Taos::Result &r) {
        if (gen != m_gen || project != m_projectId)
            return;
        QHash<QString, QString> nameById;
        if (r.ok()) {
            const QJsonArray reg = r.value.toArray();
            for (const QJsonValue &v : reg) {
                const QJsonObject o = v.toObject();
                const QString canonicalId = o.value(u"canonical_id"_s).toString();
                const QString handle = o.value(u"handle"_s).toString();
                const QString displayName = o.value(u"display_name"_s).toString();
                const QString name = !displayName.isEmpty() ? displayName : (!handle.isEmpty() ? handle : canonicalId);
                if (!canonicalId.isEmpty())
                    nameById.insert(canonicalId, name);
                if (!handle.isEmpty() && !nameById.contains(handle))
                    nameById.insert(handle, name);
            }
        }
        QVariantMap assigneeNames;
        for (const QJsonValue &v : rows) {
            const QString id = v.toObject().value(u"assignee_id"_s).toString();
            if (!id.isEmpty())
                assigneeNames.insert(id, nameById.value(id, tr("Unknown")));
        }
        m_assigneeNames = assigneeNames;
        m_assigneeNamesReady = true;
        Q_EMIT assigneeNamesChanged();
    });
}

void RoutinesEngine::toggleEnabled(const QString &routineId, bool enabled)
{
    if (!m_canManage || routineId.isEmpty() || m_projectId.isEmpty())
        return;
    const QString project = m_projectId;
    const QJsonObject body{{u"enabled"_s, enabled}};
    client()->http(u"PATCH"_s, u"/api/projects/%1/routines/%2"_s.arg(enc(project), enc(routineId)), {}, body)
        ->then(this, [this, project, routineId, enabled](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            if (!r.ok()) {
                // rollback: the UI switch must revert
                for (int i = 0; i < m_routines.size(); ++i) {
                    QVariantMap m = m_routines[i].toMap();
                    if (m.value(u"id"_s).toString() == routineId) {
                        m.insert(u"enabled"_s, !enabled);
                        m_routines[i] = m;
                        break;
                    }
                }
                Q_EMIT routinesChanged();
                setActionError(errorWords(r.error, Action::Switch));
                return;
            }
            const QJsonObject o = r.value.toObject();
            for (int i = 0; i < m_routines.size(); ++i) {
                QVariantMap m = m_routines[i].toMap();
                if (m.value(u"id"_s).toString() == routineId) {
                    m.insert(u"enabled"_s, o.value(u"enabled"_s).toBool());
                    m.insert(u"updatedAt"_s, o.value(u"updated_at"_s).toDouble());
                    if (o.contains(u"next_fire"_s))
                        m.insert(u"nextFire"_s, o.value(u"next_fire"_s).toDouble());
                    m_routines[i] = m;
                    break;
                }
            }
            Q_EMIT routinesChanged();
        });
}

void RoutinesEngine::runNow(const QString &routineId)
{
    if (!m_canManage || routineId.isEmpty() || m_projectId.isEmpty() || m_triggering)
        return;
    m_triggering = true;
    m_triggeringId = routineId;
    setActionError({});
    m_lastRunTask.clear();
    Q_EMIT triggeringChanged();
    Q_EMIT lastRunTaskChanged();
    // The answer is still wanted while the same project shows, even if the list was refreshed meanwhile.
    const QString project = m_projectId;
    client()->http(u"POST"_s, u"/api/projects/%1/routines/%2/trigger"_s.arg(enc(project), enc(routineId)))
        ->then(this, [this, project](const Taos::Result &r) {
            if (project != m_projectId)
                return;   // another project: its switch already ended the busy state
            m_triggering = false;
            m_triggeringId.clear();
            Q_EMIT triggeringChanged();
            if (!r.ok()) {
                setActionError(errorWords(r.error, Action::Run));
                return;
            }
            const QJsonObject task = r.value.toObject().value(u"task"_s).toObject();
            if (!task.value(u"id"_s).toString().isEmpty()) {
                m_lastRunTask = QVariantMap{{u"id"_s, task.value(u"id"_s).toString()}, {u"title"_s, task.value(u"title"_s).toString()}};
                Q_EMIT lastRunTaskChanged();
            }
            refresh();
        });
}

void RoutinesEngine::deleteRoutine(const QString &routineId)
{
    if (!m_canManage || routineId.isEmpty() || m_projectId.isEmpty())
        return;
    const QString project = m_projectId;
    client()->http(u"DELETE"_s, u"/api/projects/%1/routines/%2"_s.arg(enc(project), enc(routineId)))
        ->then(this, [this, project, routineId](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            if (!r.ok()) {
                setActionError(errorWords(r.error, Action::Delete));
                return;
            }
            // Remove from local list
            for (int i = 0; i < m_routines.size(); ++i) {
                if (m_routines[i].toMap().value(u"id"_s).toString() == routineId) {
                    m_routines.removeAt(i);
                    Q_EMIT routinesChanged();
                    break;
                }
            }
        });
}

void RoutinesEngine::createRoutine(const QString &title, const QString &bodyTemplate,
                                   const QString &assigneeId, const QString &triggerKind,
                                   const QString &cronExpr)
{
    if (!m_canManage || m_projectId.isEmpty())
        return;
    setCreateError({});
    const QString project = m_projectId;
    QJsonObject body;
    if (!title.isEmpty())
        body[u"title"_s] = title;
    if (!bodyTemplate.isEmpty())
        body[u"body_template"_s] = bodyTemplate;
    if (!assigneeId.isEmpty())
        body[u"assignee_id"_s] = assigneeId;
    body[u"trigger_kind"_s] = triggerKind;
    if (triggerKind == u"cron"_s && !cronExpr.isEmpty())
        body[u"cron_expr"_s] = cronExpr;
    client()->http(u"POST"_s, u"/api/projects/%1/routines"_s.arg(enc(project)), {}, body)
        ->then(this, [this, project](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            if (!r.ok()) {
                setCreateError(r.error.message().isEmpty() ? r.error.userMessage() : r.error.message());
                return;
            }
            const QJsonObject o = r.value.toObject();
            QVariantMap routine;
            routine.insert(u"id"_s, o.value(u"id"_s).toString());
            routine.insert(u"title"_s, o.value(u"title"_s).toString());
            routine.insert(u"bodyTemplate"_s, o.value(u"body_template"_s).toString());
            routine.insert(u"assigneeId"_s, o.value(u"assignee_id"_s).toString());
            routine.insert(u"triggerKind"_s, o.value(u"trigger_kind"_s).toString());
            routine.insert(u"cronExpr"_s, o.value(u"cron_expr"_s).toString());
            routine.insert(u"webhookToken"_s, o.value(u"webhook_token"_s).toString());
            routine.insert(u"enabled"_s, o.value(u"enabled"_s).toBool());
            routine.insert(u"lastFired"_s, o.value(u"last_fired"_s).toDouble());
            routine.insert(u"nextFire"_s, o.value(u"next_fire"_s).toDouble());
            m_routines.prepend(routine);
            Q_EMIT routinesChanged();
            setCreateError({});
            Q_EMIT createErrorChanged();
            Q_EMIT routineCreated(routine);
        });
}

void RoutinesEngine::updateRoutine(const QString &routineId, const QVariantMap &changes)
{
    if (!m_canManage || routineId.isEmpty() || m_projectId.isEmpty())
        return;
    const QString project = m_projectId;
    QJsonObject body;
    for (auto it = changes.cbegin(); it != changes.cend(); ++it) {
        const QVariant &v = it.value();
        if (v.isNull())
            continue;
        if (v.userType() == QMetaType::QString && v.toString().isEmpty())
            continue;
        body[wireKey(QString(it.key()))] = QJsonValue::fromVariant(v);
    }
    if (body.isEmpty())
        return;
    client()->http(u"PATCH"_s, u"/api/projects/%1/routines/%2"_s.arg(enc(project), enc(routineId)), {}, body)
        ->then(this, [this, project, routineId](const Taos::Result &r) {
            if (project != m_projectId)
                return;
            if (!r.ok()) {
                setActionError(errorWords(r.error, Action::Switch));
                return;
            }
            const QJsonObject o = r.value.toObject();
            for (int i = 0; i < m_routines.size(); ++i) {
                QVariantMap m = m_routines[i].toMap();
                if (m.value(u"id"_s).toString() == routineId) {
                    if (o.contains(u"title"_s))
                        m.insert(u"title"_s, o.value(u"title"_s).toString());
                    if (o.contains(u"body_template"_s))
                        m.insert(u"bodyTemplate"_s, o.value(u"body_template"_s).toString());
                    if (o.contains(u"assignee_id"_s))
                        m.insert(u"assigneeId"_s, o.value(u"assignee_id"_s).toString());
                    if (o.contains(u"cron_expr"_s))
                        m.insert(u"cronExpr"_s, o.value(u"cron_expr"_s).toString());
                    if (o.contains(u"enabled"_s))
                        m.insert(u"enabled"_s, o.value(u"enabled"_s).toBool());
                    if (o.contains(u"updated_at"_s))
                        m.insert(u"updatedAt"_s, o.value(u"updated_at"_s).toDouble());
                    if (o.contains(u"next_fire"_s))
                        m.insert(u"nextFire"_s, o.value(u"next_fire"_s).toDouble());
                    m_routines[i] = m;
                    break;
                }
            }
            Q_EMIT routinesChanged();
            Q_EMIT routineUpdated(QVariantMap{{u"id"_s, routineId}});
        });
}

void RoutinesEngine::clearActionError() { setActionError({}); }

void RoutinesEngine::clearCreateError() { setCreateError({}); }

void RoutinesEngine::clearLastRun()
{
    if (m_lastRunTask.isEmpty())
        return;
    m_lastRunTask.clear();
    Q_EMIT lastRunTaskChanged();
}

} // namespace Taos::ProjectsApp

namespace {
void registerRoutinesTypes() { Taos::ProjectsApp::RoutinesEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerRoutinesTypes)
