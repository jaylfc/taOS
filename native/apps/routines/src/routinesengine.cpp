// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine's reading side: the list, the agents, the presets and who is signed
// in. Rows and their words are in routinerows.cpp, changes in routinechanges.cpp.
#include "routinesengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QtQml/qqml.h>

#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

RoutinesEngine::RoutinesEngine(QObject *parent)
    : QObject(parent), m_offset(QDateTime::currentDateTime().offsetFromUtc() / 60)
{
}

Taos::Client *RoutinesEngine::client() const { return m_session ? m_session->client() : nullptr; }

void RoutinesEngine::on(Taos::Reply *reply, Then then)
{
    const int gen = m_gen;
    reply->then(this, [this, gen, then = std::move(then)](const Taos::Result &r) {
        if (gen == m_gen) // the person has not changed meanwhile
            then(r);
    });
}

void RoutinesEngine::setSession(Taos::Session *s)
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

void RoutinesEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    refresh();
}

void RoutinesEngine::setWindowActive(bool on)
{
    if (m_windowActive == on)
        return;
    m_windowActive = on;
    Q_EMIT windowActiveChanged();
    if (on && !m_loading && QDateTime::currentMSecsSinceEpoch() - m_listedAt > 30000)
        refresh();
}

void RoutinesEngine::forget()
{
    ++m_gen; // answers still on their way belong to the last person
    m_loaded = m_loading = m_again = m_forbidden = m_presetsLoaded = m_agentsFailed = false;
    m_rows = {};
    m_presets = {};
    m_agents = {};
    m_selected = m_created = 0;
    m_listedAt = 0;
    m_busy.clear();
    m_errorText.clear();
    m_actionError.clear();
    m_notice.clear();
    m_presetsError.clear();
    Q_EMIT changed();
}

void RoutinesEngine::refresh()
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
    on(Taos::Routines(c).list(), [this](const Taos::Result &r) {
        m_loading = false;
        if (r.ok()) {
            m_rows = r.value.toArray();
            m_loaded = true;
            m_forbidden = false;
            m_errorText.clear();
            m_listedAt = QDateTime::currentMSecsSinceEpoch();
            if (m_created && !routine(m_created).isEmpty())
                m_created = 0;
            else if (m_selected != m_created && routine(m_selected).isEmpty())
                m_selected = 0;
        } else if (r.error.kind() == Taos::Error::Forbidden) {
            m_forbidden = true; // not a fault: what this person may see
            m_loaded = false;
            m_rows = {};
            m_selected = 0;
            m_errorText.clear();
        } else { // the last list stays on the screen
            m_errorText = r.error.kind() == Taos::Error::Network ? tr("The controller cannot be reached.")
                                                                 : tr("The controller could not give the list.");
        }
        Q_EMIT changed();
        if (std::exchange(m_again, false))
            refresh();
    });
}

void RoutinesEngine::loadAgents()
{
    on(client()->call(u"agents.list"_s), [this](const Taos::Result &r) {
        m_agentsFailed = !r.ok();
        if (r.ok())
            m_agents = r.value.toArray();
        Q_EMIT changed();
    });
}

void RoutinesEngine::loadPresets()
{
    auto *c = client();
    if (!c || m_session->state() != Taos::Session::SignedIn || m_forbidden)
        return;
    m_presetsError.clear();
    Q_EMIT changed();
    on(Taos::Routines(c).presets(), [this](const Taos::Result &r) {
        if (r.ok()) {
            m_presets = r.value.toArray();
            m_presetsLoaded = true;
        } else {
            m_presetsError = tr("The presets could not be read.");
        }
        Q_EMIT changed();
    });
}

void RoutinesEngine::setQuery(const QString &q)
{
    if (m_query == q)
        return;
    m_query = q;
    Q_EMIT changed();
}

void RoutinesEngine::select(int id)
{
    if (m_selected == id)
        return;
    m_selected = routine(id).isEmpty() ? 0 : id;
    clearMessages();
}

void RoutinesEngine::clearMessages()
{
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
}

void RoutinesEngine::setUtcOffset(int minutes)
{
    if (m_offset == minutes)
        return;
    m_offset = minutes;
    Q_EMIT changed();
}

QJsonObject RoutinesEngine::routine(int id) const
{
    for (const QJsonValue &v : m_rows)
        if (v.toObject().value(u"id"_s).toInt() == id)
            return v.toObject();
    return {};
}

static void registerRoutinesQmlTypes()
{
    qmlRegisterType<RoutinesEngine>("Taos.Data", 1, 0, "RoutinesEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerRoutinesQmlTypes)

} // namespace Taos::Apps
