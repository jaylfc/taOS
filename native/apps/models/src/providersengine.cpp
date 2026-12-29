// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine's reading side: the list, the agents and who is signed in.
// Rows and their words are in providerrows.cpp, changes in providerchanges.cpp.
#include "providersengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QProcess>
#include <QtQml/qqml.h>

#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

ProvidersEngine::ProvidersEngine(QObject *parent) : QObject(parent)
{
    m_refreshTimer.setInterval(30000);
    connect(&m_refreshTimer, &QTimer::timeout, this, &ProvidersEngine::refresh);
}

Taos::Client *ProvidersEngine::client() const { return m_session ? m_session->client() : nullptr; }

void ProvidersEngine::on(Taos::Reply *reply, Then then)
{
    const int gen = m_gen;
    reply->then(this, [this, gen, then = std::move(then)](const Taos::Result &r) {
        if (gen == m_gen) // the person has not changed meanwhile
            then(r);
    });
}

void ProvidersEngine::setSession(Taos::Session *s)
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

void ProvidersEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    if (m_running && m_windowActive)
        m_refreshTimer.start();
    else
        m_refreshTimer.stop();
    refresh();
}

void ProvidersEngine::setWindowActive(bool on)
{
    if (m_windowActive == on)
        return;
    m_windowActive = on;
    Q_EMIT windowActiveChanged();
    if (m_running && m_windowActive)
        m_refreshTimer.start();
    else
        m_refreshTimer.stop();
    // the controller asks every provider when it lists them: not on every click into the window
    if (on && !m_loading && QDateTime::currentMSecsSinceEpoch() - m_listedAt > 30000)
        refresh();
}

void ProvidersEngine::forget()
{
    ++m_gen; // answers still on their way belong to the last person
    m_loaded = m_loading = m_again = m_forbidden = false;
    m_agentsKnown = m_agentsFailed = false;
    m_providers = {};
    m_agents = {};
    m_types = {};
    m_checked.clear();
    m_selected.clear();
    m_busy.clear();
    m_busyName.clear();
    m_messageFor.clear();
    m_errorText.clear();
    m_actionError.clear();
    m_notice.clear();
    m_listedAt = 0;
    Q_EMIT changed();
}

void ProvidersEngine::refresh()
{
    auto *c = client();
    if (!m_running || !c || m_session->state() != Taos::Session::SignedIn)
        return;
    if (!m_machines || m_machines->parent() != c) {
        m_machines = Taos::Machines::of(c);
        connect(m_machines, &Taos::Machines::changed, this, &ProvidersEngine::changed);
    }
    m_machines->refresh();
    if (m_loading) {
        m_again = true; // one list at a time: it can take over ten seconds
        return;
    }
    m_loading = true;
    Q_EMIT changed();
    if (m_types.isEmpty())
        on(Taos::Providers(c).types(), [this](const Taos::Result &r) {
            if (r.ok()) {
                m_types = r.value.toObject();
                Q_EMIT changed();
            }
        });
    loadAgents();
    on(Taos::Providers(c).list(), [this](const Taos::Result &r) {
        m_loading = false;
        if (r.ok()) {
            m_providers = r.value.toArray();
            m_loaded = true;
            m_errorText.clear();
            m_listedAt = QDateTime::currentMSecsSinceEpoch();
            m_checked.clear();
            if (provider(m_selected).isEmpty())
                m_selected.clear();
        } else {
            m_errorText = r.error.userMessage(); // the last list stays on the screen
        }
        Q_EMIT changed();
        if (std::exchange(m_again, false))
            refresh();
    });
}

void ProvidersEngine::loadAgents()
{
    on(client()->call(u"agents.list"_s), [this](const Taos::Result &r) {
        m_agentsKnown = r.ok();
        m_agentsFailed = !r.ok();
        if (r.ok())
            m_agents = r.value.toArray();
        Q_EMIT changed();
    });
}

bool ProvidersEngine::admin() const
{
    return !m_forbidden && m_session && m_session->user().value(u"is_admin"_s).toBool();
}

void ProvidersEngine::setQuery(const QString &q)
{
    if (m_query == q)
        return;
    m_query = q;
    Q_EMIT changed();
}

void ProvidersEngine::select(const QString &name)
{
    if (m_selected == name)
        return;
    // what was said about another provider and not yet seen waits for it
    if (m_messageFor.isEmpty() || m_messageFor == m_selected) {
        m_actionError.clear();
        m_notice.clear();
        m_messageFor.clear();
    }
    m_selected = provider(name).isEmpty() ? QString() : name;
    Q_EMIT changed();
}

void ProvidersEngine::clearMessages()
{
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
}

bool ProvidersEngine::openClusterApp()
{
    return QProcess::startDetached(u"taos-cluster"_s, {u"--page"_s, u"machines"_s, u"--sheet"_s, u"add"_s});
}

QJsonObject ProvidersEngine::provider(const QString &name) const
{
    for (const QJsonValue &v : m_providers)
        if (v.toObject().value(u"name"_s).toString() == name)
            return v.toObject();
    return {};
}

static void registerProvidersQmlTypes()
{
    qmlRegisterType<ProvidersEngine>("Taos.Data", 1, 0, "ProvidersEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerProvidersQmlTypes)

} // namespace Taos::Apps
