// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonValue>

#include "taosqt/client.h"

namespace Taos {

// Thin, typed-argument wrappers over Client::call() for the first apps. They
// add no state: construct one next to the Client, or per call. Each returns a
// Reply (see client.h). Results are the controller's JSON as normalised by the
// Rust client (field names are the controller's).

/// `/api/notifications`. Rows: {id, timestamp, level, title, message, read,
/// source, data, user_id, pinned}. The list holds every pinned grant row plus
/// the 20 newest others.
class TAOSQT_EXPORT Notifications
{
public:
    explicit Notifications(Client *c) : m_c(c) {}
    Reply *list(bool unreadOnly = false) const;
    Reply *markRead(qint64 id) const;
    Reply *markAllRead() const;                 ///< -> {marked}
    /// -> {outcome: "archived" | "kept_pending_request"} (a pending consent row
    /// is only marked read)
    Reply *archive(qint64 id) const;
    Reply *clear() const;                       ///< -> {archived, kept}
private:
    Client *m_c;
};

/// `/api/decisions`. `status`: "pending", "answered", "withdrawn" or empty.
class TAOSQT_EXPORT Decisions
{
public:
    explicit Decisions(Client *c) : m_c(c) {}
    Reply *list(const QString &status = {}, const QString &projectId = {}, int limit = 0) const;
    Reply *get(const QString &id) const;
    Reply *history(const QString &id) const;
    /// `value`: a string (option value, "approve", "deny", free text) or an
    /// array of strings (multi select). `other`: the "Other" text.
    Reply *answer(const QString &id, const QJsonValue &value, const QString &other = {},
                  const QString &note = {}) const;
    Reply *addNote(const QString &id, const QString &text) const;
private:
    Client *m_c;
};

/// The dashboard reads. `snapshot()` fetches activity, loaded models, scheduler
/// stats and workers together: {activity, loaded_models, scheduler, workers}.
class TAOSQT_EXPORT Dashboard
{
public:
    explicit Dashboard(Client *c) : m_c(c) {}
    Reply *snapshot() const;
    Reply *activity() const;
    Reply *loadedModels() const;
    Reply *schedulerStats() const;
    Reply *schedulerTasks(int limit = 50) const;
    Reply *workers() const;
private:
    Client *m_c;
};

/// `/api/models` and friends.
class TAOSQT_EXPORT Models
{
public:
    explicit Models(Client *c) : m_c(c) {}
    Reply *catalog() const;
    Reply *workers() const;
    Reply *providers() const;
    Reply *downloads() const;
    Reply *startDownload(const QString &appId, const QString &variantId) const;
    Reply *downloadProgress(const QString &downloadId) const;
    Reply *deleteModel(const QString &modelId) const;
private:
    Client *m_c;
};

/// `/api/channels`, with the secret store for tokens (admin only). A token goes
/// in and is never read back.
class TAOSQT_EXPORT Channels
{
public:
    explicit Channels(Client *client) : m_c(client) {}
    Reply *list() const;
    Reply *kinds() const;
    Reply *live() const;
    Reply *secretNames() const;
    Reply *createSecret(const QString &name, const QString &value) const;
    Reply *deleteSecret(const QString &name) const;
    Reply *add(const QString &agent, const QString &type, const QJsonObject &config) const;
    Reply *setEnabled(qint64 id, bool enabled) const;
    Reply *remove(const QString &agent, const QString &type) const;

private:
    Client *m_c;
};

/// `/api/providers`. Everything but `types` and `list` is admin only. Rows are
/// {name, type, url, enabled, status, category, models, api_key_secret (a NAME), ...};
/// a field the controller did not send is null. `list` can take well over ten seconds.
class TAOSQT_EXPORT Providers
{
public:
    explicit Providers(Client *c) : m_c(c) {}
    Reply *types() const;                                   ///< -> {all, cloud, local}
    Reply *list() const;
    Reply *test(const QString &type, const QString &url) const; ///< -> {reachable, response_ms, models, error}
    /// `fields`: {name, type, url?, api_key_secret?} -> {status, name, models_source?}
    Reply *add(const QJsonObject &fields) const;
    /// `patch`: {enabled?, auto_manage?, keep_alive_minutes?, url?, api_key_secret?}. Changes in place.
    Reply *patch(const QString &name, const QJsonObject &patch) const;
    Reply *remove(const QString &name) const;               ///< the saved key stays
    Reply *start(const QString &name) const;
    Reply *stop(const QString &name, bool force = false) const;
private:
    Client *m_c;
};

/// Memory (`/api/memory/*`, taosmd). Stats and settings are admin only, the session
/// catalog is not. A store the controller does not have is null, never zero.
class TAOSQT_EXPORT Memory
{
public:
    explicit Memory(Client *c) : m_c(c) {}
    Reply *capabilities() const; ///< -> {name, version, capabilities}
    Reply *stats() const;        ///< -> {kg, archive, vector, crystals}
    Reply *catalogStats() const; ///< -> {total_sessions, days_cataloged, last_split_date}
    Reply *sessionsOn(const QString &date) const;
    Reply *search(const QString &query) const;
    Reply *session(int id) const; ///< -> the session and its archive_lines
    Reply *index(const QJsonObject &what) const; ///< {date} or {start_date, end_date}
    Reply *rebuild() const;
    Reply *settings() const;
    Reply *settingsSchema() const;
    Reply *setSettings(const QJsonObject &changes) const;
    Reply *model() const; ///< -> {model, supported}
    Reply *setModel(const QString &model) const; ///< empty: the built-in default
    Reply *endpoint() const;                     ///< -> {url, is_local, reachable, tier}
    Reply *setEndpoint(const QString &url) const;
    Reply *agentConfig(const QString &name) const;
    Reply *setAgentConfig(const QString &name, const QJsonObject &config) const;

private:
    Client *m_c;
};

/// The keys providers use (`/api/secrets`, admin only). Write only: there is no read.
/// `value` is a key: clear the field and the string once the call returns its Reply.
class TAOSQT_EXPORT Secrets
{
public:
    explicit Secrets(Client *c) : m_c(c) {}
    Reply *create(const QString &name, const QString &value, const QString &description = {}) const;
    Reply *replace(const QString &name, const QString &value) const;
    Reply *remove(const QString &name) const;
private:
    Client *m_c;
};

/// `/api/tasks`, the controller's routines. Admin only, reads included. Schedules are cron text in UTC.
class TAOSQT_EXPORT Routines
{
public:
    explicit Routines(Client *c) : m_c(c) {}
    Reply *list() const;    ///< [{id, name, agent_name, schedule, command, description, enabled, last_run, next_run}]
    Reply *presets() const; ///< [{id, name, description, tasks}]
    /// `fields`: {name, schedule, command, agent_name?, description?} -> {id}
    Reply *create(const QJsonObject &fields) const;
    /// `patch`: {name?, schedule?, command?, description?, enabled?}. The agent cannot be changed.
    Reply *update(qint64 id, const QJsonObject &patch) const;
    Reply *remove(qint64 id) const;
    Reply *applyPreset(qint64 id, const QString &agent) const; ///< -> {tasks_created}
private:
    Client *m_c;
};

/// Projects and kanban cards (`/api/projects/...`, routes of tinyagentos/routes/projects.py). Session callers
/// name the actor in claim, release, close and comment (`claimer_id` and friends: the person's id from
/// `auth.me`). Cards are the controller's JSON (see taos-client `projects::Task`).
class TAOSQT_EXPORT Projects
{
public:
    explicit Projects(Client *c) : m_c(c) {}
    /// `GET /api/projects?status=` -> [project]
    Reply *list(const QString &status = {}) const;
    /// `GET /api/projects/{id}`
    Reply *get(const QString &id) const;
    /// `GET /api/projects/{pid}/tasks?status=` -> [task]; every row (paging comes with the controller route)
    Reply *tasks(const QString &projectId, const QString &status = {}) const;
    /// `GET /api/projects/{pid}/tasks/ready?limit=`
    Reply *ready(const QString &projectId, int limit = 0) const;
    /// `GET /api/projects/{pid}/tasks/{tid}`
    Reply *task(const QString &projectId, const QString &taskId) const;
    /// `GET /api/projects/tasks/{tid}/context` -> {goal, ancestry, blockers}
    Reply *context(const QString &taskId) const;
    /// `GET /api/projects/tasks/aggregate?status=` -> [{project_id, name, slug, tasks}]  ("My work")
    Reply *aggregate(const QString &status = {}) const;
    /// `POST /api/projects/{pid}/tasks`
    Reply *create(const QString &projectId, const QJsonObject &fields) const;
    /// `PATCH /api/projects/{pid}/tasks/{tid}` with `patch` as the body
    Reply *update(const QString &projectId, const QString &taskId, const QJsonObject &patch) const;
    /// `POST .../claim`, `.../release`, `.../close`, `.../reopen`, `.../unquarantine`
    Reply *claim(const QString &projectId, const QString &taskId, const QString &actor) const;
    Reply *release(const QString &projectId, const QString &taskId, const QString &actor, bool strike = true) const;
    Reply *close(const QString &projectId, const QString &taskId, const QString &actor, const QString &reason = {}) const;
    Reply *reopen(const QString &projectId, const QString &taskId, const QString &actor) const;
    Reply *unquarantine(const QString &projectId, const QString &taskId) const;
    /// `GET/POST .../comments`
    Reply *comments(const QString &projectId, const QString &taskId) const;
    Reply *addComment(const QString &projectId, const QString &taskId, const QString &author, const QString &body) const;
    /// `GET/POST .../checklist-items`
    Reply *checklist(const QString &projectId, const QString &taskId) const;
    Reply *addChecklistItem(const QString &projectId, const QString &taskId, const QString &text) const;
    /// `GET/POST .../relationships`
    Reply *relationships(const QString &projectId, const QString &taskId, const QString &direction = {}) const;
    Reply *addRelationship(const QString &projectId, const QString &taskId, const QString &toTaskId, const QString &kind) const;
    /// `GET /api/projects/{pid}/activity?limit=`
    Reply *activity(const QString &projectId, int limit = 0) const;
private:
    Reply *task_(const char *op, const QString &p, const QString &t, QJsonObject extra = {}) const;
    Client *m_c;
};

/// The person's calendar (`/api/calendar/...`). Rows are the controller's (calendar_models.py): events carry
/// {id, calendar_id, title, start, end, all_day, tzid, location, notes, attendees, rrule, recurrence_id,
/// parent_id, version}. Writes put `version` in the body; a stale one fails with a conflict.
class TAOSQT_EXPORT Calendar
{
public:
    explicit Calendar(Client *c) : m_c(c) {}
    Reply *calendars() const;
    Reply *createCalendar(const QJsonObject &body) const;
    /// [start, end), both ISO with an offset. Repeating events come as occurrences.
    Reply *events(const QString &start, const QString &end) const;
    Reply *event(const QString &id) const;
    Reply *createEvent(const QJsonObject &body) const;
    Reply *updateEvent(const QString &id, const QJsonObject &body) const;
    /// `body`: {start, end} or {shift_days}, with occurrence? and version?
    Reply *moveEvent(const QString &id, const QJsonObject &body) const;
    /// `occurrence` empty: the whole event. `version` 0: not checked.
    Reply *deleteEvent(const QString &id, const QString &occurrence = {}, qint64 version = 0) const;
    Reply *restoreEvent(const QString &id, const QString &occurrence = {}) const;
private:
    Client *m_c;
};

/// Files of a location: "workspace", "agent:<name>", "project:<slug>" (the files
/// routes take the project SLUG). Paths are relative to the location root. There is
/// deliberately no purge here: trashing can always be undone.
class TAOSQT_EXPORT Files
{
public:
    explicit Files(Client *c) : m_c(c) {}
    /// Stream an absolute local file into folder `dir`. -> {name, path, size, ...}
    Reply *upload(const QString &location, const QString &dir, const QString &localFile) const;
    /// Write a file to the absolute path `dest`; an existing one is refused unless
    /// `overwrite`. -> {bytes, content_type, dest}
    Reply *download(const QString &location, const QString &path, const QString &dest, bool overwrite = false) const;
    /// The same for any controller path starting with /api/.
    Reply *downloadPath(const QString &apiPath, const QString &dest, bool overwrite = false) const;
    Reply *list(const QString &location, const QString &dir = {}) const;   ///< -> [entry]
    Reply *mkdir(const QString &location, const QString &path) const;
    Reply *trash(const QString &location, const QString &path) const;      ///< move to the trash
    Reply *stats(const QString &location) const;                          ///< -> {total_files, total_size}
    Reply *trashList(const QString &location) const;                      ///< -> {items}
    Reply *restore(const QString &location, const QString &itemId) const;
    /// The path of the folder watch, for Client::openStream (query {path: dir}).
    static QString watchPath(const QString &location);
    /// The controller route of a location; empty for one that has no file routes.
    static QString root(const QString &location);
private:
    Client *m_c;
};

} // namespace Taos
