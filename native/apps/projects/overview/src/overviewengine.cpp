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

QString OverviewEngine::errorWords(const Taos::Error &e)
{
    QString m = e.message().trimmed();
    if (m.isEmpty() || e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server)
        return e.userMessage();
    m[0] = m[0].toUpper();
    if (!m.endsWith(u'.'))
        m += u'.';
    return m;
}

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
    m_countsError.clear();
    m_lastUpdated = 0;
    m_members.clear();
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

void OverviewEngine::fetchProject(int gen)
{
    const QString path = u"/api/projects/%1"_s.arg(enc(m_projectId));
    client()->http(u"GET"_s, path)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
            else
                setState(u"error"_s, r.error.userMessage());
            return;
        }
        const QJsonObject o = r.value.toObject();
        m_name = o.value(u"name"_s).toString();
        m_description = o.value(u"description"_s).toString();
        m_lead = o.value(u"lead_member_id"_s).toString();
        m_createdAt = o.value(u"created_at"_s).toDouble();
        Q_EMIT projectChanged();
        if (m_state == u"loading"_s)
            setState(u"ready"_s);
    });
}

void OverviewEngine::fetchDecisions(int gen)
{
    Taos::Decisions(client()).list(u"pending"_s, m_projectId)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            m_countsError = errorWords(r.error);
            Q_EMIT countsChanged();
            return;
        }
        const QJsonArray items = r.value.toObject().value(u"items"_s).toArray();
        m_waiting = items.size();
        m_waitingKnown = true;
        m_countsError.clear();
        m_lastUpdated = nowSecs();
        Q_EMIT countsChanged();
        if (m_state == u"loading"_s)
            setState(u"ready"_s);
    });
}

void OverviewEngine::fetchMembers(int gen)
{
    const QString path = u"/api/projects/%1/members"_s.arg(enc(m_projectId));
    client()->http(u"GET"_s, path)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok())
            return;
        const QJsonArray rows = r.value.toObject().value(u"items"_s).toArray();
        QVariantList out;
        for (const QJsonValue &v : rows) {
            const QJsonObject o = v.toObject();
            const QString id = o.value(u"member_id"_s).toString();
            const QString name = o.value(u"name"_s).toString();
            out << QVariantMap{{u"id"_s, id}, {u"name"_s, name.isEmpty() ? id : name}, {u"kind"_s, o.value(u"member_kind"_s).toString()},
                               {u"lead"_s, o.value(u"is_lead"_s).toBool() || o.value(u"is_lead"_s).toInt() != 0}};
        }
        m_members = out;
        Q_EMIT membersChanged();
    });
}

} // namespace Taos::ProjectsApp

namespace {
void registerOverviewEngine() { Taos::ProjectsApp::OverviewEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerOverviewEngine)
