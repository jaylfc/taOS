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

} // namespace Taos
