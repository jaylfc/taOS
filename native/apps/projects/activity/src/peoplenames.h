// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Who an id in a project's log is, the same answer on the Activity tab and on the Overview: the signed-in person, an
// agent by its registry name, a member the registry does not name, or nobody known. An id is never a name.
#include <QHash>
#include <QJsonArray>
#include <QString>

namespace Taos::ProjectsApp::Activity {

class PeopleNames
{
public:
    /// Take the answers of GET /api/projects/{id}/members (its items) and GET /api/agents/registry.
    void set(const QJsonArray &members, const QJsonArray &registry);
    void clear();
    /// One person, whether the log used the agent's handle or its id.
    QString key(const QString &actorId) const { return m_alias.value(actorId, actorId); }
    bool knows(const QString &actorId) const { return m_names.contains(key(actorId)); }
    /// "You" for the signed-in person, empty for someone nobody knows.
    QString name(const QString &actorId, const QString &personId) const;

private:
    QHash<QString, QString> m_names;   ///< person key -> name
    QHash<QString, QString> m_alias;   ///< agent handle -> canonical id
};

} // namespace Taos::ProjectsApp::Activity
