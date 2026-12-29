// SPDX-License-Identifier: AGPL-3.0-or-later
#include "taosqt/api.h"

#include <QUrl>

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

Reply *Channels::list() const { return m_c->call(u"channels.list"_s); }
Reply *Channels::kinds() const { return m_c->call(u"channels.kinds"_s); }
Reply *Channels::live() const { return m_c->call(u"channels.live"_s); }
Reply *Channels::secretNames() const { return m_c->call(u"channels.secret_names"_s); }
Reply *Channels::createSecret(const QString &name, const QString &value) const
{
    return m_c->call(u"channels.secret_create"_s, {{u"name"_s, name}, {u"value"_s, value}});
}
Reply *Channels::deleteSecret(const QString &name) const
{
    return m_c->call(u"channels.secret_delete"_s, {{u"name"_s, name}});
}
Reply *Channels::add(const QString &agent, const QString &type, const QJsonObject &config) const
{
    return m_c->call(u"channels.add"_s, {{u"agent"_s, agent}, {u"type"_s, type}, {u"config"_s, config}});
}
Reply *Channels::setEnabled(qint64 id, bool enabled) const
{
    return m_c->call(u"channels.set_enabled"_s, {{u"id"_s, id}, {u"enabled"_s, enabled}});
}
Reply *Channels::remove(const QString &agent, const QString &type) const
{
    return m_c->call(u"channels.remove"_s, {{u"agent"_s, agent}, {u"type"_s, type}});
}

Reply *Memory::capabilities() const { return m_c->call(u"memory.capabilities"_s); }
Reply *Memory::stats() const { return m_c->call(u"memory.stats"_s); }
Reply *Memory::catalogStats() const { return m_c->call(u"memory.catalog_stats"_s); }
Reply *Memory::sessionsOn(const QString &date) const { return m_c->call(u"memory.sessions_on"_s, {{u"date"_s, date}}); }
Reply *Memory::search(const QString &query) const { return m_c->call(u"memory.search"_s, {{u"query"_s, query}}); }
Reply *Memory::session(int id) const { return m_c->call(u"memory.session"_s, {{u"id"_s, id}}); }
Reply *Memory::index(const QJsonObject &what) const { return m_c->call(u"memory.index"_s, what); }
Reply *Memory::rebuild() const { return m_c->call(u"memory.rebuild"_s); }
Reply *Memory::settings() const { return m_c->call(u"memory.settings"_s); }
Reply *Memory::settingsSchema() const { return m_c->call(u"memory.settings_schema"_s); }
Reply *Memory::setSettings(const QJsonObject &changes) const
{
    return m_c->call(u"memory.set_settings"_s, {{u"changes"_s, changes}});
}
Reply *Memory::model() const { return m_c->call(u"memory.model"_s); }
Reply *Memory::setModel(const QString &model) const
{
    return m_c->call(u"memory.set_model"_s,
                     model.isEmpty() ? QJsonObject{{u"clear"_s, true}} : QJsonObject{{u"model"_s, model}});
}
Reply *Memory::endpoint() const { return m_c->call(u"memory.endpoint"_s); }
Reply *Memory::setEndpoint(const QString &url) const { return m_c->call(u"memory.set_endpoint"_s, {{u"url"_s, url}}); }
Reply *Memory::agentConfig(const QString &name) const { return m_c->call(u"memory.agent_config"_s, {{u"name"_s, name}}); }
Reply *Memory::setAgentConfig(const QString &name, const QJsonObject &config) const
{
    return m_c->call(u"memory.set_agent_config"_s, {{u"name"_s, name}, {u"config"_s, config}});
}

Reply *Providers::types() const { return m_c->call(u"providers.types"_s); }
Reply *Providers::list() const { return m_c->call(u"providers.list"_s); }
Reply *Providers::test(const QString &type, const QString &url) const
{
    return m_c->call(u"providers.test"_s, {{u"type"_s, type}, {u"url"_s, url}});
}
Reply *Providers::add(const QJsonObject &fields) const { return m_c->call(u"providers.add"_s, fields); }
Reply *Providers::patch(const QString &name, const QJsonObject &patch) const
{
    return m_c->call(u"providers.patch"_s, {{u"name"_s, name}, {u"patch"_s, patch}});
}
Reply *Providers::remove(const QString &name) const
{
    return m_c->call(u"providers.remove"_s, {{u"name"_s, name}});
}
Reply *Providers::start(const QString &name) const { return m_c->call(u"providers.start"_s, {{u"name"_s, name}}); }
Reply *Providers::stop(const QString &name, bool force) const
{
    return m_c->call(u"providers.stop"_s, {{u"name"_s, name}, {u"force"_s, force}});
}

Reply *Secrets::create(const QString &name, const QString &value, const QString &description) const
{
    return m_c->call(u"secrets.create"_s,
                     {{u"name"_s, name}, {u"value"_s, value}, {u"description"_s, description}});
}
Reply *Secrets::replace(const QString &name, const QString &value) const
{
    return m_c->call(u"secrets.replace"_s, {{u"name"_s, name}, {u"value"_s, value}});
}
Reply *Secrets::remove(const QString &name) const { return m_c->call(u"secrets.delete"_s, {{u"name"_s, name}}); }

Reply *Routines::list() const { return m_c->call(u"routines.list"_s); }
Reply *Routines::presets() const { return m_c->call(u"routines.presets"_s); }
Reply *Routines::create(const QJsonObject &fields) const { return m_c->call(u"routines.create"_s, fields); }
Reply *Routines::update(qint64 id, const QJsonObject &patch) const
{
    return m_c->call(u"routines.update"_s, {{u"id"_s, id}, {u"patch"_s, patch}});
}
Reply *Routines::remove(qint64 id) const { return m_c->call(u"routines.delete"_s, {{u"id"_s, id}}); }
Reply *Routines::applyPreset(qint64 id, const QString &agent) const
{
    return m_c->call(u"routines.apply_preset"_s, {{u"id"_s, id}, {u"agent_name"_s, agent}});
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

namespace {
QString segment(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }
// "" for a path with "." or ".." in it: the caller then sends nothing.
QString filePath(const QString &path)
{
    QStringList out;
    for (const QString &part : path.split(u'/', Qt::SkipEmptyParts)) {
        if (part == "."_L1 || part == ".."_L1)
            return {};
        out << segment(part);
    }
    return out.join(u'/');
}
// A path the client refuses without sending: it does not start with "/".
const QString kRefused = u"invalid-file-path"_s;
} // namespace

QString Files::root(const QString &location)
{
    if (location == "workspace"_L1)
        return u"/api/workspace"_s;
    const QString name = location.section(u':', 1);
    if (name.isEmpty() || name == "."_L1 || name == ".."_L1)
        return {};
    if (location.startsWith("agent:"_L1))
        return u"/api/agents/%1/workspace"_s.arg(segment(name));
    if (location.startsWith("project:"_L1))
        return u"/api/projects/%1"_s.arg(segment(name));
    return {};
}
QString Files::watchPath(const QString &location)
{
    const QString r = root(location);
    return r.isEmpty() ? QString() : r + u"/files/watch"_s;
}
Reply *Files::upload(const QString &location, const QString &dir, const QString &localFile) const
{
    return m_c->call(u"files.upload"_s, {{u"location"_s, location}, {u"dir"_s, dir}, {u"path"_s, localFile}});
}
Reply *Files::download(const QString &location, const QString &path, const QString &dest, bool overwrite) const
{
    return m_c->call(u"files.download"_s,
                     {{u"location"_s, location}, {u"path"_s, path}, {u"dest"_s, dest}, {u"overwrite"_s, overwrite}});
}
Reply *Calendar::calendars() const { return m_c->call(u"calendar.calendars"_s); }
Reply *Calendar::createCalendar(const QJsonObject &body) const
{
    return m_c->call(u"calendar.create_calendar"_s, {{u"body"_s, body}});
}
Reply *Calendar::events(const QString &start, const QString &end) const
{
    return m_c->call(u"calendar.events"_s, {{u"start"_s, start}, {u"end"_s, end}});
}
Reply *Calendar::event(const QString &id) const { return m_c->call(u"calendar.event"_s, {{u"id"_s, id}}); }
Reply *Calendar::createEvent(const QJsonObject &body) const
{
    return m_c->call(u"calendar.create_event"_s, {{u"body"_s, body}});
}
Reply *Calendar::updateEvent(const QString &id, const QJsonObject &body) const
{
    return m_c->call(u"calendar.update_event"_s, {{u"id"_s, id}, {u"body"_s, body}});
}
Reply *Calendar::moveEvent(const QString &id, const QJsonObject &body) const
{
    return m_c->call(u"calendar.move_event"_s, {{u"id"_s, id}, {u"body"_s, body}});
}
Reply *Calendar::deleteEvent(const QString &id, const QString &occurrence, qint64 version) const
{
    QJsonObject args{{u"id"_s, id}};
    if (!occurrence.isEmpty())
        args.insert(u"occurrence"_s, occurrence);
    if (version > 0)
        args.insert(u"version"_s, version);
    return m_c->call(u"calendar.delete_event"_s, args);
}
Reply *Calendar::restoreEvent(const QString &id, const QString &occurrence) const
{
    QJsonObject args{{u"id"_s, id}};
    if (!occurrence.isEmpty())
        args.insert(u"occurrence"_s, occurrence);
    return m_c->call(u"calendar.restore_event"_s, args);
}
Reply *Files::downloadPath(const QString &apiPath, const QString &dest, bool overwrite) const
{
    return m_c->call(u"http.download"_s, {{u"path"_s, apiPath}, {u"dest"_s, dest}, {u"overwrite"_s, overwrite}});
}
Reply *Files::list(const QString &location, const QString &dir) const
{
    const QString r = root(location);
    QJsonObject q;
    if (!dir.isEmpty())
        q.insert(u"path"_s, dir);
    return m_c->http(u"GET"_s, r.isEmpty() ? kRefused : r + u"/files"_s, q);
}
Reply *Files::mkdir(const QString &location, const QString &path) const
{
    const QString r = root(location);
    return m_c->http(u"POST"_s, r.isEmpty() ? kRefused : r + u"/mkdir"_s, {}, QJsonObject{{u"path"_s, path}});
}
Reply *Files::trash(const QString &location, const QString &path) const
{
    const QString r = root(location), p = filePath(path);
    return m_c->http(u"DELETE"_s, r.isEmpty() || p.isEmpty() ? kRefused : r + u"/files/"_s + p);
}
Reply *Files::stats(const QString &location) const
{
    const QString r = root(location);
    return m_c->http(u"GET"_s, r.isEmpty() ? kRefused : r + u"/stats"_s);
}
Reply *Files::trashList(const QString &location) const
{
    const QString r = root(location);
    return m_c->http(u"GET"_s, r.isEmpty() ? kRefused : r + u"/trash"_s);
}
Reply *Files::restore(const QString &location, const QString &itemId) const
{
    const QString r = root(location);
    const bool bad = r.isEmpty() || itemId.isEmpty() || itemId == "."_L1 || itemId == ".."_L1;
    return m_c->http(u"POST"_s, bad ? kRefused : r + u"/trash/"_s + segment(itemId) + u"/restore"_s);
}

} // namespace Taos
