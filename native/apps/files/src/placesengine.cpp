// SPDX-License-Identifier: AGPL-3.0-or-later
#include "placesengine.h"

#include <algorithm>

#include "taosqt/machines.h"

using namespace Qt::StringLiterals;

namespace Taos::FilesApp {

PlacesEngine::PlacesEngine(QObject *parent)
    : QObject(parent),
      m_rows({u"id"_s, u"group"_s, u"parent"_s, u"name"_s, u"kind"_s, u"state"_s, u"stateText"_s, u"can"_s,
              u"location"_s, u"lastSeen"_s, u"isController"_s}, u"id"_s)
{
    m_timer.setInterval(30000);
    connect(&m_timer, &QTimer::timeout, this, [this] {
        if (m_waiting == 0) // a slow controller is waited for, not asked over itself
            refresh();
    });
}

void PlacesEngine::setClient(Taos::Client *c)
{
    if (m_client)
        m_client->disconnect(this);
    m_client = c;
}

Taos::Client *PlacesEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void PlacesEngine::setRefreshMs(int ms)
{
    m_timer.setInterval(ms);
    Q_EMIT activeChanged();
}

void PlacesEngine::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    if (!on) {
        m_timer.stop();
        ++m_gen;
        m_waiting = 0;
        return;
    }
    if (Taos::Client *c = client()) {
        // another person or another controller: nothing of the last one stays
        connect(c, &Taos::Client::credentialsChanged, this, &PlacesEngine::forget, Qt::UniqueConnection);
        connect(c, &Taos::Client::baseUrlChanged, this, &PlacesEngine::forget, Qt::UniqueConnection);
        connect(Taos::Machines::of(c), &Taos::Machines::changed, this, &PlacesEngine::rebuild,
                Qt::UniqueConnection);
    }
    rebuild(); // this computer and its places are there before any answer
    m_timer.start();
    refresh();
}

void PlacesEngine::forget()
{
    m_known = {};
    rebuild();
    if (m_active)
        refresh();
}

void PlacesEngine::refresh()
{
    if (!m_active || !client())
        return;
    ++m_gen;
    m_waiting = 0;
    ask(&Known::workers, u"/api/cluster/workers"_s, {});
    ask(&Known::locations, u"/api/files/locations"_s, {});
    ask(&Known::folders, u"/api/shared-folders"_s, {});
    ask(&Known::projects, u"/api/projects"_s, u"items"_s);
    ask(&Known::agents, u"/api/agents"_s, {});
    Taos::Machines::of(client())->refresh();
}

/// `items`: the key holding the list when the answer is an object.
void PlacesEngine::ask(Source Known::*source, const QString &path, const QString &items)
{
    ++m_waiting;
    const int gen = m_gen;
    client()->http(u"GET"_s, path)->then(this, [this, gen, source, items](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        --m_waiting;
        Source &s = m_known.*source;
        const QJsonValue list = items.isEmpty() ? r.value : r.value.toObject().value(items);
        if (r.ok() && list.isArray()) {
            s.rows = list.toArray();
            s.state = u"ready"_s;
        } else {
            const auto kind = r.ok() ? Taos::Error::Decode : r.error.kind();
            s.state = kind == Taos::Error::Network ? u"offline"_s
                      : kind == Taos::Error::Unauthenticated ? u"signedout"_s
                      : kind == Taos::Error::Forbidden ? u"refused"_s : u"error"_s;
            // away: what was last said stays, marked. Not allowed to see: it goes.
            if (s.state == "signedout"_L1 || s.state == "refused"_L1)
                s.rows = {};
        }
        rebuild();
    });
}

void PlacesEngine::rebuild()
{
    if (Taos::Client *c = client()) {
        Taos::Machines *machines = Taos::Machines::of(c);
        QVariantMap controller = machines->controller();
        controller.remove(u"is_controller"_s);
        m_known.controller = QJsonObject::fromVariantMap(controller);
        m_known.isHere = [machines](const QVariantMap &row) { return machines->isHere(row); };
    } else {
        m_known.isHere = {}; // never one that points into a client that is gone
    }
    const QJsonArray rows = placeRows(m_known);
    m_rows.setRows(rows);

    const auto worst = [](std::initializer_list<const Source *> sources) {
        for (const char *state : {"loading", "offline", "signedout", "refused", "error"})
            for (const Source *s : sources)
                if (s->state == QLatin1String(state))
                    return s->state;
        return u"ready"_s;
    };
    const Known &k = m_known;
    m_state = worst({&k.workers, &k.locations, &k.folders, &k.projects, &k.agents});
    QString shared = worst({&k.folders, &k.projects, &k.agents});
    if (shared == "ready"_L1 && std::none_of(rows.begin(), rows.end(), [](const QJsonValue &v) {
            return v.toObject().value(u"group"_s).toString() == "shared"_L1;
        }))
        shared = u"empty"_s;
    const auto group = [](const QString &id, const QString &title, const QString &state) {
        return QVariant(QVariantMap{{u"group"_s, id}, {u"title"_s, title}, {u"state"_s, state},
                                    {u"text"_s, state == "empty"_L1 ? u"Nothing is shared yet"_s : stateWords(state)}});
    };
    m_groups = {group(u"devices"_s, u"Your devices"_s, k.workers.state), group(u"places"_s, u"Places"_s, u"ready"_s),
                group(u"shared"_s, u"Shared"_s, shared), group(u"bin"_s, u"Bin"_s, u"ready"_s)};
    Q_EMIT changed();
}

} // namespace Taos::FilesApp
