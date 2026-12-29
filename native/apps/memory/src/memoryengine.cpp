// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine's reading side: who is signed in and what has been asked. What the
// pages say is in memoryviews.cpp and memorysessions.cpp, changes in memorychanges.cpp.
#include "memoryengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QtQml/qqml.h>

#include "memorywords.h"
#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

MemoryEngine::MemoryEngine(QObject *parent) : QObject(parent) {}

Taos::Client *MemoryEngine::client() const { return m_session ? m_session->client() : nullptr; }

void MemoryEngine::on(Taos::Reply *reply, Then then)
{
    const int gen = m_gen;
    reply->then(this, [this, gen, then = std::move(then)](const Taos::Result &r) {
        if (gen == m_gen) // the person has not changed meanwhile
            then(r);
    });
}

void MemoryEngine::load(Read &read, const QString &op, const QJsonObject &args)
{
    const int seq = ++read.seq;
    read.loading = true;
    Read *into = &read; // a member of this engine, never an entry of m_configs
    on(client()->call(op, args), [this, into, seq](const Taos::Result &r) {
        if (seq != into->seq)
            return;
        into->loading = false;
        if (r.ok()) {
            into->value = r.value;
            into->loaded = true;
            into->error.clear();
        } else {
            into->error = Words::why(r.error); // the last answer stays
        }
        if (into == &m_caps && !m_page.isEmpty()) {
            bool shown = false;
            for (const QVariant &p : pages())
                shown |= p.toMap().value(u"id"_s).toString() == m_page;
            if (!shown)
                m_page = u"overview"_s;
        }
        Q_EMIT changed();
    });
}

void MemoryEngine::setSession(Taos::Session *s)
{
    if (m_session == s)
        return;
    if (m_session)
        QObject::disconnect(m_session, &Taos::Session::userChanged, this, nullptr);
    m_session = s;
    if (m_session)
        connect(m_session, &Taos::Session::userChanged, this, [this] {
            forget();
            refresh();
        });
    Q_EMIT sessionChanged();
    refresh();
}

void MemoryEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    refresh();
}

void MemoryEngine::setWindowActive(bool on)
{
    if (m_windowActive == on)
        return;
    m_windowActive = on;
    Q_EMIT windowActiveChanged();
    if (on && !loading() && QDateTime::currentMSecsSinceEpoch() - m_readAt > 30000)
        refresh();
}

void MemoryEngine::forget()
{
    ++m_gen; // answers still on their way belong to the last person
    for (Read *r : {&m_caps, &m_stats, &m_catalog, &m_agentList, &m_endpoint, &m_memoryModel, &m_settings, &m_schema,
                    &m_day, &m_found, &m_lines, &m_choices})
        *r = {};
    m_configs.clear();
    m_forbidden = false;
    m_date.clear();
    m_query.clear();
    m_agentName.clear();
    m_sorting.clear();
    m_busy.clear();
    m_actionError.clear();
    m_notice.clear();
    m_edits.clear();
    m_runs.clear();
    m_open = 0;
    m_readAt = 0;
    Q_EMIT changed();
}

bool MemoryEngine::admin() const
{
    return !m_forbidden && m_session && m_session->user().value(u"is_admin"_s).toBool();
}

bool MemoryEngine::loading() const
{
    return m_caps.loading || m_stats.loading || m_catalog.loading || m_agentList.loading || m_endpoint.loading
           || m_settings.loading || m_schema.loading || m_memoryModel.loading;
}

void MemoryEngine::refresh()
{
    auto *c = client();
    if (!m_running || !c || m_session->state() != Taos::Session::SignedIn)
        return;
    m_readAt = QDateTime::currentMSecsSinceEpoch();
    load(m_catalog, u"memory.catalog_stats"_s);
    load(m_agentList, u"agents.list"_s);
    load(m_memoryModel, u"memory.model"_s);
    if (admin()) { // the rest answers a member with a refusal: it is not asked
        load(m_caps, u"memory.capabilities"_s);
        load(m_stats, u"memory.stats"_s);
        load(m_endpoint, u"memory.endpoint"_s);
        load(m_settings, u"memory.settings"_s);
        load(m_schema, u"memory.settings_schema"_s);
        if (!m_agentName.isEmpty())
            readConfig(m_agentName);
    }
    if (!m_date.isEmpty())
        load(m_day, u"memory.sessions_on"_s, {{u"date"_s, m_date}});
    if (!m_query.isEmpty())
        load(m_found, u"memory.search"_s, {{u"query"_s, m_query}});
    if (m_open > 0)
        load(m_lines, u"memory.session"_s, {{u"id"_s, m_open}});
    Q_EMIT changed();
}

void MemoryEngine::setPage(const QString &page)
{
    if (m_page == page)
        return;
    m_page = page;
    m_actionError.clear();
    m_notice.clear();
    if (page == u"sessions"_s && m_date.isEmpty())
        showDay(Words::today().toString(Qt::ISODate));
    Q_EMIT changed();
}

void MemoryEngine::clearMessages()
{
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
}

bool MemoryEngine::has(const QString &capability) const
{
    const QJsonArray all = m_caps.object().value(u"capabilities"_s).toArray();
    return all.isEmpty() || all.contains(capability); // as the web app: nothing said shows all
}

static void registerMemoryQmlTypes() { qmlRegisterType<MemoryEngine>("Taos.Data", 1, 0, "MemoryEngine"); }
Q_COREAPP_STARTUP_FUNCTION(registerMemoryQmlTypes)

} // namespace Taos::Apps
