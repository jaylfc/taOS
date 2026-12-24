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

} // namespace

QString RoutinesEngine::errorWords(const Taos::Error &e)
{
    QString m = e.message().trimmed();
    if (m.isEmpty() || e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server)
        return e.userMessage();
    m[0] = m[0].toUpper();
    if (!m.endsWith(u'.'))
        m += u'.';
    return m;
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
    m_triggering = false;
    m_triggerError.clear();
    m_actionError.clear();
    Q_EMIT projectIdChanged();
    Q_EMIT routinesChanged();
    Q_EMIT triggeringChanged();
    Q_EMIT triggerErrorChanged();
    Q_EMIT actionErrorChanged();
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
        applyRoutines(rows);
        if (landed)
            landed();
    });
}

void RoutinesEngine::applyRoutines(const QJsonArray &rows)
{
    // Collect unique assignee IDs
    QStringList assigneeIds;
    for (const QJsonValue &v : rows) {
        const QJsonObject r = v.toObject();
        const QString assigneeId = r.value(u"assignee_id"_s).toString();
        if (!assigneeId.isEmpty() && !assigneeIds.contains(assigneeId)) {
            assigneeIds << assigneeId;
        }
    }

    // Fetch agent registry to resolve names
    auto fetchRegistry = [this, rows, assigneeIds]() {
        client()->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, rows, assigneeIds](const Taos::Result &r) {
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
            // Build routines list with assignee names
            QVariantList out;
            QVariantMap assigneeNames;
            for (const QJsonValue &v : rows) {
                const QJsonObject r = v.toObject();
                const QString assigneeId = r.value(u"assignee_id"_s).toString();
                const QString assigneeName = assigneeId.isEmpty() ? QString() : nameById.value(assigneeId, assigneeId);
                if (!assigneeId.isEmpty())
                    assigneeNames.insert(assigneeId, assigneeName);
                QVariantMap row;
                row.insert(u"id"_s, r.value(u"id"_s).toString());
                row.insert(u"title"_s, r.value(u"title"_s).toString());
                row.insert(u"bodyTemplate"_s, r.value(u"body_template"_s).toString());
                row.insert(u"assigneeId"_s, assigneeId);
                row.insert(u"assigneeName"_s, assigneeName);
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
            m_routines = out;
            m_assigneeNames = assigneeNames;
            Q_EMIT routinesChanged();
        });
    };

    if (assigneeIds.isEmpty()) {
        // No assignees to resolve, just build the list
        QVariantList out;
        QVariantMap assigneeNames;
        for (const QJsonValue &v : rows) {
            const QJsonObject r = v.toObject();
            const QString assigneeId = r.value(u"assignee_id"_s).toString();
            QVariantMap row;
            row.insert(u"id"_s, r.value(u"id"_s).toString());
            row.insert(u"title"_s, r.value(u"title"_s).toString());
            row.insert(u"bodyTemplate"_s, r.value(u"body_template"_s).toString());
            row.insert(u"assigneeId"_s, assigneeId);
            row.insert(u"assigneeName"_s, QString());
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
        m_routines = out;
        m_assigneeNames = assigneeNames;
        Q_EMIT routinesChanged();
    } else {
        fetchRegistry();
    }
}

void RoutinesEngine::toggleEnabled(const QString &routineId, bool enabled)
{
    if (!m_canManage || routineId.isEmpty() || m_projectId.isEmpty())
        return;
    const int gen = m_gen;
    const QJsonObject body{{u"enabled"_s, enabled}};
    client()->http(u"PATCH"_s, u"/api/projects/%1/routines/%2"_s.arg(enc(m_projectId), enc(routineId)), {}, body)
        ->then(this, [this, gen, routineId, enabled](const Taos::Result &r) {
            if (gen != m_gen)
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
                setActionError(errorWords(r.error));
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
    m_triggerError.clear();
    Q_EMIT triggeringChanged();
    Q_EMIT triggerErrorChanged();
    const int gen = m_gen;
    client()->http(u"POST"_s, u"/api/projects/%1/routines/%2/trigger"_s.arg(enc(m_projectId), enc(routineId)))
        ->then(this, [this, gen, routineId](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            m_triggering = false;
            Q_EMIT triggeringChanged();
            if (!r.ok()) {
                m_triggerError = errorWords(r.error);
                Q_EMIT triggerErrorChanged();
                return;
            }
            const QJsonObject o = r.value.toObject();
            // Update the routine with the new last_fired and next_fire
            if (o.contains(u"task"_s)) {
                const QJsonObject task = o.value(u"task"_s).toObject();
                // task created, refresh the routine list to show updated times
                refresh();
            } else {
                // No task in response, just refresh to update last_fired/next_fire
                refresh();
            }
        });
}

void RoutinesEngine::deleteRoutine(const QString &routineId)
{
    if (!m_canManage || routineId.isEmpty() || m_projectId.isEmpty())
        return;
    const int gen = m_gen;
    client()->http(u"DELETE"_s, u"/api/projects/%1/routines/%2"_s.arg(enc(m_projectId), enc(routineId)))
        ->then(this, [this, gen, routineId](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            if (!r.ok()) {
                setActionError(errorWords(r.error));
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

void RoutinesEngine::clearActionError() { setActionError({}); }

} // namespace Taos::ProjectsApp

namespace {
void registerRoutinesTypes() { Taos::ProjectsApp::RoutinesEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerRoutinesTypes)
