// SPDX-License-Identifier: AGPL-3.0-or-later
// Every change. Rules that hold throughout:
//  - nothing is sent that the controller would store and then silently skip;
//  - a switch sets a state, it never toggles;
//  - the server's error text is never shown;
//  - after every change the list is read again: the controller answers
//    "updated" even for a routine that is not there.
#include "routinesengine.h"

#include <utility>

#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

bool RoutinesEngine::begin(const QString &op)
{
    if (!client() || !m_loaded || m_forbidden || !m_busy.isEmpty())
        return false;
    m_busy = op;
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
    return true;
}

void RoutinesEngine::finish(const Taos::Result &r, const QString &notice)
{
    const QString op = std::exchange(m_busy, QString());
    bool again = true;
    if (r.ok()) {
        m_notice = notice;
    } else {
        switch (r.error.kind()) {
        case Taos::Error::Forbidden:
            m_actionError = tr("Only an administrator can change routines.");
            break;
        case Taos::Error::NotFound:
            m_actionError = op == u"preset"_s ? tr("That preset no longer exists.") : tr("That routine no longer exists.");
            break;
        case Taos::Error::Network:
        case Taos::Error::Server:
        case Taos::Error::Decode:
            m_actionError = tr("The controller did not answer properly. It may have been done, so check the list.");
            break;
        default:
            m_actionError = tr("The controller did not accept that.");
            again = false;
        }
    }
    if (again)
        refresh();
    Q_EMIT changed();
    Q_EMIT done(op, r.ok());
}

QString RoutinesEngine::problem(const QVariantMap &fields) const
{
    if (fields.value(u"name"_s).toString().trimmed().isEmpty())
        return tr("Give it a name.");
    if (fields.value(u"command"_s).toString().trimmed().isEmpty())
        return tr("Say what it should do.");
    return describe(fields.value(u"schedule"_s).toString()).value(u"problem"_s).toString();
}

namespace {
QJsonObject wire(const QVariantMap &fields)
{
    return {{u"name"_s, fields.value(u"name"_s).toString().trimmed()},
            {u"schedule"_s, fields.value(u"schedule"_s).toString().simplified()},
            {u"command"_s, fields.value(u"command"_s).toString().trimmed()},
            {u"description"_s, fields.value(u"description"_s).toString().trimmed()}};
}
} // namespace

void RoutinesEngine::create(const QVariantMap &fields)
{
    if (!begin(u"create"_s))
        return;
    if (const QString why = problem(fields); !why.isEmpty()) {
        m_busy.clear();
        m_actionError = why;
        Q_EMIT changed();
        Q_EMIT done(u"create"_s, false);
        return;
    }
    QJsonObject body = wire(fields);
    if (const QString agent = fields.value(u"agent"_s).toString(); !agent.isEmpty())
        body.insert(u"agent_name"_s, agent);
    const QString name = body.value(u"name"_s).toString();
    on(Taos::Routines(client()).create(body), [this, name](const Taos::Result &r) {
        if (r.ok())
            m_selected = m_created = r.value.toObject().value(u"id"_s).toInt();
        finish(r, tr("Added %1.").arg(name));
    });
}

void RoutinesEngine::update(int id, const QVariantMap &fields)
{
    if (!begin(u"update"_s))
        return;
    const QString why = routine(id).isEmpty() ? tr("That routine no longer exists.") : problem(fields);
    if (!why.isEmpty()) {
        m_busy.clear();
        m_actionError = why;
        Q_EMIT changed();
        Q_EMIT done(u"update"_s, false);
        return;
    }
    on(Taos::Routines(client()).update(id, wire(fields)),
       [this](const Taos::Result &r) { finish(r, tr("Saved.")); });
}

void RoutinesEngine::setEnabled(int id, bool on_)
{
    if (routine(id).isEmpty() || !begin(u"switch"_s))
        return;
    on(Taos::Routines(client()).update(id, {{u"enabled"_s, on_}}), [this, id, on_](const Taos::Result &r) {
        for (qsizetype i = 0; r.ok() && i < m_rows.size(); ++i) { // ahead of the next list
            QJsonObject row = m_rows.at(i).toObject();
            if (row.value(u"id"_s).toInt() == id) {
                row.insert(u"enabled"_s, on_);
                m_rows.replace(i, row);
            }
        }
        finish(r, {});
    });
}

void RoutinesEngine::remove(int id)
{
    if (!begin(u"remove"_s))
        return;
    const QString name = routine(id).value(u"name"_s).toString();
    if (routine(id).isEmpty()) {
        m_busy.clear();
        m_actionError = tr("That routine no longer exists.");
        Q_EMIT changed();
        Q_EMIT done(u"remove"_s, false);
        return;
    }
    on(Taos::Routines(client()).remove(id), [this, id, name](const Taos::Result &r) {
        for (qsizetype i = m_rows.size() - 1; r.ok() && i >= 0; --i)
            if (m_rows.at(i).toObject().value(u"id"_s).toInt() == id)
                m_rows.removeAt(i);
        if (r.ok() && m_selected == id)
            m_selected = 0;
        finish(r, tr("Deleted %1.").arg(name));
    });
}

void RoutinesEngine::applyPreset(int id, const QString &agent)
{
    if (!begin(u"preset"_s))
        return;
    if (agent.isEmpty()) {
        m_busy.clear();
        m_actionError = tr("Choose an agent.");
        Q_EMIT changed();
        Q_EMIT done(u"preset"_s, false);
        return;
    }
    const QString who = agentTitle(agent);
    on(Taos::Routines(client()).applyPreset(id, agent), [this, who](const Taos::Result &r) {
        const int n = r.value.toObject().value(u"tasks_created"_s).toInt();
        finish(r, n == 1 ? tr("Added 1 routine for %1.").arg(who) : tr("Added %1 routines for %2.").arg(n).arg(who));
    });
}

} // namespace Taos::Apps
