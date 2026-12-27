// SPDX-License-Identifier: AGPL-3.0-or-later
#include "overviewengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>

#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }
double nowSecs() { return QDateTime::currentMSecsSinceEpoch() / 1000.0; }
} // namespace

OverviewEngine::OverviewEngine(QObject *parent) : QObject(parent)
{
    m_timer.setInterval(30000);
    connect(&m_timer, &QTimer::timeout, this, [this] {
        if (m_active)
            refresh();
    });
}

void OverviewEngine::registerTypes() { qmlRegisterType<OverviewEngine>("Taos.Projects", 1, 0, "OverviewEngine"); }

Taos::Client *OverviewEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void OverviewEngine::setState(const QString &s, const QString &err)
{
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void OverviewEngine::clearProject()
{
    m_name.clear();
    m_description.clear();
    m_lead.clear();
    m_createdAt = 0;
    m_waiting = 0;
    m_waitingKnown = false;
    m_decisionsError.clear();
    m_membersError.clear();
    m_countsError.clear();
    m_lastUpdated = 0;
    m_members.clear();
    m_namesKnown = false;
}

void OverviewEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    clearProject();
    Q_EMIT projectIdChanged();
    Q_EMIT projectChanged();
    Q_EMIT countsChanged();
    Q_EMIT membersChanged();
    setState(id.isEmpty() ? u"none"_s : u"loading"_s);
    if (m_active)
        refresh();
}

void OverviewEngine::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    if (on) {
        refresh();
        m_timer.start();
    } else {
        m_timer.stop();
    }
}

void OverviewEngine::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_name.isEmpty())
        setState(u"loading"_s);
    fetchProject(gen);
    fetchDecisions(gen);
    fetchMembers(gen);
}

void OverviewEngine::setCountsError()
{
    // Plain sentences only: the controller's own words are never shown.
    QStringList parts;
    if (!m_decisionsError.isEmpty())
        parts << m_decisionsError;
    if (!m_membersError.isEmpty())
        parts << m_membersError;
    m_countsError = parts.join(u' ');
    Q_EMIT countsChanged();
}

void OverviewEngine::fetchProject(int gen)
{
    const QString path = u"/api/projects/%1"_s.arg(enc(m_projectId));
    client()->http(u"GET"_s, path)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            // With the project already on screen, a failed refresh keeps it; the page says how old it is.
            if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
            else
                setState(u"error"_s, tr("Could not load this project. Check the connection to your home device and try again."));
            return;
        }
        const QJsonObject o = r.value.toObject();
        m_name = o.value(u"name"_s).toString();
        m_description = o.value(u"description"_s).toString();
        m_lead = o.value(u"lead_member_id"_s).toString();
        m_createdAt = o.value(u"created_at"_s).toDouble();
        m_lastUpdated = nowSecs();
        Q_EMIT projectChanged();
        if (m_state != u"ready"_s)
            setState(u"ready"_s);
    });
}

void OverviewEngine::fetchDecisions(int gen)
{
    Taos::Decisions(client()).list(u"pending"_s, m_projectId)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            m_decisionsError = tr("The waiting count could not be loaded.");
            setCountsError();
            return;
        }
        // decisions.list answers the list itself; a plain {"items": [...]} is read too
        const QJsonArray items = r.value.isArray() ? r.value.toArray() : r.value.toObject().value(u"items"_s).toArray();
        m_waiting = items.size();
        m_waitingKnown = true;
        m_decisionsError.clear();
        setCountsError();
    });
}

void OverviewEngine::fetchMembers(int gen)
{
    const QString path = u"/api/projects/%1/members"_s.arg(enc(m_projectId));
    client()->http(u"GET"_s, path)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            // Keep the members already shown and say that they could not be refreshed.
            m_membersError = tr("The members could not be loaded.");
            setCountsError();
            return;
        }
        m_membersError.clear();
        setCountsError();
        const QJsonArray rows = r.value.toObject().value(u"items"_s).toArray();
        // The members route answers ids only; names come from the agent registry, as in the Members panel.
        client()->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, gen, rows](const Taos::Result &reg) {
            if (gen != m_gen)
                return;
            if (reg.ok()) {     // a failed answer keeps the names already known
                m_names.clear();
                for (const QJsonValue &v : reg.value.toArray()) {
                    const QJsonObject o = v.toObject();
                    const QString id = o.value(u"canonical_id"_s).toString();
                    const QString handle = o.value(u"handle"_s).toString();
                    const QString shown = o.value(u"display_name"_s).toString();
                    const QString name = shown.isEmpty() ? handle : shown;
                    if (name.isEmpty())
                        continue;
                    if (!id.isEmpty())
                        m_names.insert(id, name);
                    if (!handle.isEmpty() && !m_names.contains(handle))
                        m_names.insert(handle, name);
                }
            }
            applyMembers(rows);
        });
    });
}

void OverviewEngine::applyMembers(const QJsonArray &rows)
{
    QVariantList out;
    for (const QJsonValue &v : rows) {
        const QJsonObject o = v.toObject();
        const QString id = o.value(u"member_id"_s).toString();
        // an id means nothing to a person, so a member without a known name is just a member
        out << QVariantMap{{u"id"_s, id}, {u"name"_s, m_names.value(id, tr("Member"))}, {u"kind"_s, o.value(u"member_kind"_s).toString()},
                           {u"lead"_s, o.value(u"is_lead"_s).toBool() || o.value(u"is_lead"_s).toInt() != 0}};
    }
    m_members = out;
    m_namesKnown = true;
    Q_EMIT membersChanged();
}

} // namespace Taos::ProjectsApp

namespace {
void registerOverviewEngine() { Taos::ProjectsApp::OverviewEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerOverviewEngine)
