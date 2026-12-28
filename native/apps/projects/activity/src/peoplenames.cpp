// SPDX-License-Identifier: AGPL-3.0-or-later
#include "peoplenames.h"

#include <QCoreApplication>
#include <QJsonObject>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp::Activity {

void PeopleNames::set(const QJsonArray &members, const QJsonArray &registry)
{
    clear();
    for (const QJsonValue &v : registry) {
        const QJsonObject o = v.toObject();
        const QString id = o.value(u"canonical_id"_s).toString();
        const QString handle = o.value(u"handle"_s).toString();
        const QString display = o.value(u"display_name"_s).toString();
        if (id.isEmpty())
            continue;
        m_names.insert(id, !display.isEmpty() ? display : !handle.isEmpty() ? handle
                                                        : QCoreApplication::translate("PeopleNames", "Unknown"));
        if (!handle.isEmpty() && handle != id)
            m_alias.insert(handle, id);
    }
    for (const QJsonValue &v : members) {
        // no route gives the name of a member the registry does not know; an id is never shown
        const QString id = v.toObject().value(u"member_id"_s).toString();
        if (!id.isEmpty() && !knows(id))
            m_names.insert(id, QCoreApplication::translate("PeopleNames", "A project member"));
    }
}

void PeopleNames::clear()
{
    m_names.clear();
    m_alias.clear();
}

QString PeopleNames::name(const QString &actorId, const QString &personId) const
{
    const QString who = key(actorId);
    if (!personId.isEmpty() && who == key(personId))
        return QCoreApplication::translate("PeopleNames", "You");
    return m_names.value(who);
}

} // namespace Taos::ProjectsApp::Activity
