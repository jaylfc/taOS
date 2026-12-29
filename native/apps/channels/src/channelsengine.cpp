// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine's reading side: the list, what is running, the kinds, the agents
// and who is signed in. Rows and their words are in channelrows.cpp, changes in
// channelchanges.cpp.
#include "channelsengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QtQml/qqml.h>

#include <utility>

#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

ChannelsEngine::ChannelsEngine(QObject *parent) : QObject(parent) {}

Taos::Client *ChannelsEngine::client() const { return m_session ? m_session->client() : nullptr; }

void ChannelsEngine::on(Taos::Reply *reply, Then then)
{
    const int gen = m_gen;
    reply->then(this, [this, gen, then = std::move(then)](const Taos::Result &r) {
        if (gen == m_gen) // the person has not changed meanwhile
            then(r);
    });
}

void ChannelsEngine::setSession(Taos::Session *s)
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

void ChannelsEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    refresh();
}

void ChannelsEngine::setWindowActive(bool on)
{
    if (m_windowActive == on)
        return;
    m_windowActive = on;
    Q_EMIT windowActiveChanged();
    if (on && !m_loading && QDateTime::currentMSecsSinceEpoch() - m_listedAt > 30000)
        refresh();
}

void ChannelsEngine::forget()
{
    ++m_gen; // answers still on their way belong to the last person
    m_loaded = m_loading = m_again = m_agentsFailed = false;
    m_kindsRead = m_secretsRead = m_liveKnown = m_canSave = false;
    m_rows = {};
    m_kinds = {};
    m_agents = {};
    m_live = {};
    m_secrets.clear();
    m_selected = m_created = 0;
    m_listedAt = 0;
    m_busy.clear();
    m_errorText.clear();
    m_actionError.clear();
    m_notice.clear();
    m_formError.clear();
    Q_EMIT changed();
}

void ChannelsEngine::refresh()
{
    auto *c = client();
    if (!m_running || !c || m_session->state() != Taos::Session::SignedIn)
        return;
    if (m_loading) {
        m_again = true;
        return;
    }
    m_loading = true;
    Q_EMIT changed();
    loadAgents();
    loadForm(); // kind names for the rows, secret names for what may be shown
    on(Taos::Channels(c).live(), [this](const Taos::Result &r) {
        m_liveKnown = r.ok();
        m_live = r.ok() ? r.value.toArray() : QJsonArray();
        Q_EMIT changed();
    });
    on(Taos::Channels(c).list(), [this](const Taos::Result &r) {
        m_loading = false;
        if (r.ok()) {
            m_rows = r.value.toArray();
            m_loaded = true;
            m_errorText.clear();
            m_listedAt = QDateTime::currentMSecsSinceEpoch();
            if (m_created && !channel(m_created).isEmpty())
                m_created = 0;
            else if (m_selected != m_created && channel(m_selected).isEmpty())
                m_selected = 0;
        } else { // the last list stays on the screen
            m_errorText = r.error.kind() == Taos::Error::Network ? tr("The controller cannot be reached.")
                                                                 : tr("The controller could not give the list.");
        }
        Q_EMIT changed();
        if (std::exchange(m_again, false))
            refresh();
    });
}

void ChannelsEngine::loadAgents()
{
    on(client()->call(u"agents.list"_s), [this](const Taos::Result &r) {
        m_agentsFailed = !r.ok();
        if (r.ok())
            m_agents = r.value.toArray();
        Q_EMIT changed();
    });
}

void ChannelsEngine::loadForm()
{
    auto *c = client();
    if (!c || m_session->state() != Taos::Session::SignedIn)
        return;
    m_formError.clear();
    on(Taos::Channels(c).kinds(), [this](const Taos::Result &r) {
        if (r.ok()) {
            m_kinds = r.value.toArray();
            m_kindsRead = true;
        } else {
            m_formError = tr("The kinds of channel could not be read.");
        }
        Q_EMIT changed();
    });
    on(Taos::Channels(c).secretNames(), [this](const Taos::Result &r) {
        m_canSave = r.ok();
        if (r.ok()) {
            m_secrets.clear();
            for (const QJsonValue &v : r.value.toArray())
                m_secrets << v.toString();
        }
        // a member is refused: not a fault, they type the name of a saved one
        if (r.ok() || r.error.kind() == Taos::Error::Forbidden)
            m_secretsRead = true;
        else
            m_formError = tr("The saved secrets could not be read.");
        Q_EMIT changed();
    });
}

void ChannelsEngine::setQuery(const QString &q)
{
    if (m_query == q)
        return;
    m_query = q;
    Q_EMIT changed();
}

void ChannelsEngine::select(int id)
{
    if (m_selected == id)
        return;
    m_selected = channel(id).isEmpty() ? 0 : id;
    clearMessages();
}

void ChannelsEngine::clearMessages()
{
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
}

QJsonObject ChannelsEngine::channel(int id) const
{
    for (const QJsonValue &v : m_rows)
        if (v.toObject().value(u"id"_s).toInt() == id)
            return v.toObject();
    return {};
}

static void registerChannelsQmlTypes()
{
    qmlRegisterType<ChannelsEngine>("Taos.Data", 1, 0, "ChannelsEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerChannelsQmlTypes)

} // namespace Taos::Apps
