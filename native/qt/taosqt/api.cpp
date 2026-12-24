// SPDX-License-Identifier: AGPL-3.0-or-later
#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos {

Reply *Notifications::list(bool unreadOnly) const
{
    return m_c->call(u"notifications.list"_s, {{u"unread_only"_s, unreadOnly}});
}
Reply *Notifications::markRead(qint64 id) const
{
    return m_c->call(u"notifications.mark_read"_s, {{u"id"_s, id}});
}
Reply *Notifications::markAllRead() const { return m_c->call(u"notifications.mark_all_read"_s); }
Reply *Notifications::archive(qint64 id) const
{
    return m_c->call(u"notifications.archive"_s, {{u"id"_s, id}});
}
Reply *Notifications::clear() const { return m_c->call(u"notifications.clear"_s); }

Reply *Decisions::list(const QString &status, const QString &projectId, int limit) const
{
    QJsonObject a;
    if (!status.isEmpty())
        a.insert(u"status"_s, status);
    if (!projectId.isEmpty())
        a.insert(u"project_id"_s, projectId);
    if (limit > 0)
        a.insert(u"limit"_s, limit);
    return m_c->call(u"decisions.list"_s, a);
}
Reply *Decisions::get(const QString &id) const { return m_c->call(u"decisions.get"_s, {{u"id"_s, id}}); }
Reply *Decisions::history(const QString &id) const { return m_c->call(u"decisions.history"_s, {{u"id"_s, id}}); }
Reply *Decisions::answer(const QString &id, const QJsonValue &value, const QString &other, const QString &note) const
{
    QJsonObject a{{u"id"_s, id}};
    if (!value.isNull() && !value.isUndefined())
        a.insert(u"value"_s, value);
    if (!other.isEmpty())
        a.insert(u"other"_s, other);
    if (!note.isEmpty())
        a.insert(u"note"_s, note);
    return m_c->call(u"decisions.answer"_s, a);
}
Reply *Decisions::addNote(const QString &id, const QString &text) const
{
    return m_c->call(u"decisions.add_note"_s, {{u"id"_s, id}, {u"text"_s, text}});
}

Reply *Dashboard::snapshot() const { return m_c->call(u"dashboard.snapshot"_s); }
Reply *Dashboard::activity() const { return m_c->call(u"dashboard.activity"_s); }
Reply *Dashboard::loadedModels() const { return m_c->call(u"dashboard.loaded_models"_s); }
Reply *Dashboard::schedulerStats() const { return m_c->call(u"dashboard.scheduler_stats"_s); }
Reply *Dashboard::schedulerTasks(int limit) const
{
    return m_c->call(u"dashboard.scheduler_tasks"_s, {{u"limit"_s, limit}});
}
Reply *Dashboard::workers() const { return m_c->call(u"dashboard.workers"_s); }

Reply *Models::catalog() const { return m_c->call(u"models.catalog"_s); }
Reply *Models::workers() const { return m_c->call(u"models.workers"_s); }
Reply *Models::providers() const { return m_c->call(u"models.providers"_s); }
Reply *Models::downloads() const { return m_c->call(u"models.downloads"_s); }
Reply *Models::startDownload(const QString &appId, const QString &variantId) const
{
    return m_c->call(u"models.start_download"_s, {{u"app_id"_s, appId}, {u"variant_id"_s, variantId}});
}
Reply *Models::downloadProgress(const QString &downloadId) const
{
    return m_c->call(u"models.download_progress"_s, {{u"download_id"_s, downloadId}});
}
Reply *Models::deleteModel(const QString &modelId) const
{
    return m_c->call(u"models.delete"_s, {{u"model_id"_s, modelId}});
}

Reply *Projects::task_(const char *op, const QString &p, const QString &t, QJsonObject extra) const
{
    extra.insert(u"project_id"_s, p);
    extra.insert(u"task_id"_s, t);
    return m_c->call(QString::fromLatin1(op), extra);
}
Reply *Projects::list(const QString &status) const
{
    QJsonObject a;
    if (!status.isEmpty())
        a.insert(u"status"_s, status);
    return m_c->call(u"projects.list"_s, a);
}
Reply *Projects::get(const QString &id) const { return m_c->call(u"projects.get"_s, {{u"id"_s, id}}); }
Reply *Projects::tasks(const QString &p, const QString &status) const
{
    QJsonObject a{{u"project_id"_s, p}};
    if (!status.isEmpty())
        a.insert(u"status"_s, status);
    return m_c->call(u"tasks.list"_s, a);
}
Reply *Projects::ready(const QString &p, int limit) const
{
    QJsonObject a{{u"project_id"_s, p}};
    if (limit > 0)
        a.insert(u"limit"_s, limit);
    return m_c->call(u"tasks.ready"_s, a);
}
Reply *Projects::task(const QString &p, const QString &t) const { return task_("tasks.get", p, t); }
Reply *Projects::context(const QString &t) const { return m_c->call(u"tasks.context"_s, {{u"task_id"_s, t}}); }
Reply *Projects::aggregate(const QString &status) const
{
    QJsonObject a;
    if (!status.isEmpty())
        a.insert(u"status"_s, status);
    return m_c->call(u"tasks.aggregate"_s, a);
}
Reply *Projects::create(const QString &p, const QJsonObject &fields) const
{
    QJsonObject a = fields;
    a.insert(u"project_id"_s, p);
    return m_c->call(u"tasks.create"_s, a);
}
Reply *Projects::update(const QString &p, const QString &t, const QJsonObject &patch) const
{
    return task_("tasks.update", p, t, {{u"patch"_s, patch}});
}
Reply *Projects::claim(const QString &p, const QString &t, const QString &actor) const
{
    return task_("tasks.claim", p, t, {{u"claimer_id"_s, actor}});
}
Reply *Projects::release(const QString &p, const QString &t, const QString &actor, bool strike) const
{
    return task_("tasks.release", p, t, {{u"releaser_id"_s, actor}, {u"strike"_s, strike}});
}
Reply *Projects::close(const QString &p, const QString &t, const QString &actor, const QString &reason) const
{
    QJsonObject x{{u"closed_by"_s, actor}};
    if (!reason.isEmpty())
        x.insert(u"reason"_s, reason);
    return task_("tasks.close", p, t, x);
}
Reply *Projects::reopen(const QString &p, const QString &t, const QString &actor) const
{
    return task_("tasks.reopen", p, t, {{u"reopened_by"_s, actor}});
}
Reply *Projects::unquarantine(const QString &p, const QString &t) const { return task_("tasks.unquarantine", p, t); }
Reply *Projects::comments(const QString &p, const QString &t) const { return task_("comments.list", p, t); }
Reply *Projects::addComment(const QString &p, const QString &t, const QString &author, const QString &body) const
{
    return task_("comments.add", p, t, {{u"author_id"_s, author}, {u"body"_s, body}});
}
Reply *Projects::checklist(const QString &p, const QString &t) const { return task_("checklist.list", p, t); }
Reply *Projects::addChecklistItem(const QString &p, const QString &t, const QString &text) const
{
    return task_("checklist.add", p, t, {{u"text"_s, text}});
}
Reply *Projects::relationships(const QString &p, const QString &t, const QString &direction) const
{
    QJsonObject x;
    if (!direction.isEmpty())
        x.insert(u"direction"_s, direction);
    return task_("relationships.list", p, t, x);
}
Reply *Projects::addRelationship(const QString &p, const QString &t, const QString &to, const QString &kind) const
{
    return task_("relationships.add", p, t, {{u"to_task_id"_s, to}, {u"kind"_s, kind}});
}
Reply *Projects::activity(const QString &p, int limit) const
{
    QJsonObject a{{u"project_id"_s, p}};
    if (limit > 0)
        a.insert(u"limit"_s, limit);
    return m_c->call(u"activity.list"_s, a);
}

} // namespace Taos
