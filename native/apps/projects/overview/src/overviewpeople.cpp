// SPDX-License-Identifier: AGPL-3.0-or-later
#include "overviewpeople.h"

#include <algorithm>

#include <QCoreApplication>
#include <QJsonObject>
#include <QUrl>
#include <QtQml/qqml.h>

#include "activitywords.h"
#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

struct Person {
    QString name;
    int claims = 0;
    int closes = 0;
    QString claimsText;
    QString closesText;
    int total = 0;
};

struct Event {
    double at = 0;
    QString actor;
    QString kind;
    QString cardId;
};
} // namespace

OverviewPeople::OverviewPeople(QObject *parent) : QObject(parent)
{
    m_timer.setInterval(30000);
    connect(&m_timer, &QTimer::timeout, this, [this] {
        if (m_active)
            refresh();
    });
}

void OverviewPeople::registerTypes() { qmlRegisterType<OverviewPeople>("Taos.Projects", 1, 0, "OverviewPeople"); }

Taos::Client *OverviewPeople::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

bool OverviewPeople::refused(const Taos::Error &error)
{
    const auto kind = error.kind();
    return kind == Taos::Error::Forbidden || kind == Taos::Error::NotFound || kind == Taos::Error::Unauthenticated;
}

QString OverviewPeople::memberName(const QString &id) const
{
    const auto it = m_names.constFind(id);
    if (it != m_names.constEnd() && !it.value().isEmpty())
        return it.value();
    return tr("Unknown member");
}

QString OverviewPeople::countText(const QJsonValue &v, int *value) const
{
    // A missing count is unknown. It is never shown as zero.
    if (!v.isDouble()) {
        *value = 0;
        return tr("Unknown");
    }
    *value = v.toInt();
    return QString::number(*value);
}

void OverviewPeople::clearShown()
{
    m_people.clear();
    m_recent.clear();
    m_leaderboard = {};
    m_activity = {};
    m_titles.clear();
    m_names.clear();
    m_namesDone = false;
    m_namesOk = false;
    m_statsDone = false;
    m_activityDone = false;
    m_peopleOutcome.clear();
    m_recentOutcome.clear();
    Q_EMIT peopleChanged();
    Q_EMIT recentChanged();
}

void OverviewPeople::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen; // an answer already on the way belongs to the previous project
    clearShown();
    Q_EMIT projectIdChanged();
    setPeopleState(id.isEmpty() ? u"none"_s : u"loading"_s, {});
    setRecentState(id.isEmpty() ? u"none"_s : u"loading"_s, {});
    if (m_active)
        refresh();
}

void OverviewPeople::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    if (on) {
        refresh();
        m_timer.start();
    } else {
        ++m_gen;
        m_timer.stop();
    }
}

void OverviewPeople::setWantPeople(bool on)
{
    if (on == m_wantPeople)
        return;
    m_wantPeople = on;
    Q_EMIT wantPeopleChanged();
    if (on && m_active)
        refresh();
}

void OverviewPeople::setWantRecent(bool on)
{
    if (on == m_wantRecent)
        return;
    m_wantRecent = on;
    Q_EMIT wantRecentChanged();
    if (on && m_active)
        refresh();
}

void OverviewPeople::refresh()
{
    if (!m_active || m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    m_namesDone = false;
    m_namesOk = false;
    m_statsDone = false;
    m_activityDone = false;
    fetchNames(gen);
    if (m_wantPeople)
        fetchStats(gen);
    if (m_wantRecent)
        fetchActivity(gen);
}

void OverviewPeople::setPeopleState(const QString &state, const QString &error)
{
    if (state == m_peopleState && error == m_peopleError)
        return;
    m_peopleState = state;
    m_peopleError = error;
    Q_EMIT stateChanged();
    if (state == u"empty"_s)
        Q_EMIT announcement(tr("No one has claimed or closed a card in the last 500 board events."));
    else if (state == u"error"_s || state == u"refused"_s)
        Q_EMIT announcement(error);
    else if (state == u"ready"_s)
        Q_EMIT announcement(tr("Who does the work is up to date."));
}

void OverviewPeople::setRecentState(const QString &state, const QString &error)
{
    if (state == m_recentState && error == m_recentError)
        return;
    m_recentState = state;
    m_recentError = error;
    Q_EMIT stateChanged();
    if (state == u"empty"_s)
        Q_EMIT announcement(tr("Nothing has happened on this project yet."));
    else if (state == u"error"_s || state == u"refused"_s)
        Q_EMIT announcement(error);
    else if (state == u"ready"_s)
        Q_EMIT announcement(tr("What just happened is up to date."));
}

void OverviewPeople::updateNamesNote()
{
    const bool show = m_namesDone && !m_namesOk
                      && (m_peopleState == u"ready"_s || m_peopleState == u"empty"_s || m_recentState == u"ready"_s
                          || m_recentState == u"empty"_s);
    const QString note = show ? tr("Names could not be loaded.") : QString();
    if (note == m_namesNote)
        return;
    m_namesNote = note;
    Q_EMIT stateChanged();
}

void OverviewPeople::fetchNames(int gen)
{
    client()->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen || !m_active)
            return;
        m_namesDone = true;
        m_namesOk = r.ok();
        m_names.clear();
        if (r.ok()) {
            const QJsonArray rows = r.value.isArray() ? r.value.toArray() : r.value.toObject().value(u"items"_s).toArray();
            for (const QJsonValue &v : rows) {
                const QJsonObject o = v.toObject();
                const QString id = o.value(u"canonical_id"_s).toString();
                const QString handle = o.value(u"handle"_s).toString();
                const QString shown = o.value(u"display_name"_s).toString();
                const QString name = !shown.isEmpty() ? shown : handle;
                if (name.isEmpty())
                    continue;
                if (!id.isEmpty())
                    m_names.insert(id, name);
                if (!handle.isEmpty())
                    m_names.insert(handle, name);
            }
        }
        publishPeople();
        publishRecent();
        updateNamesNote();
    });
}

void OverviewPeople::fetchStats(int gen)
{
    const QString path = u"/api/projects/%1/community/stats"_s.arg(enc(m_projectId));
    client()->http(u"GET"_s, path)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen || !m_active)
            return;
        m_statsDone = true;
        m_leaderboard = {};
        if (!r.ok()) {
            m_peopleOutcome = refused(r.error) ? u"refused"_s : u"error"_s;
            m_peopleError = refused(r.error) ? tr("You do not have access to this project, or it no longer exists.")
                                             : tr("Could not load who does the work. Check the connection to your home device and try again.");
        } else {
            const QJsonObject o = r.value.toObject();
            const QJsonValue board = o.value(u"leaderboard"_s);
            if (!o.contains(u"leaderboard"_s) || !board.isArray()) {
                m_peopleOutcome = u"error"_s;
                m_peopleError = tr("Could not read who does the work.");
            } else {
                m_leaderboard = board.toArray();
                m_peopleOutcome = m_leaderboard.isEmpty() ? u"empty"_s : u"ok"_s;
                m_peopleError.clear();
            }
        }
        publishPeople();
    });
}

void OverviewPeople::fetchActivity(int gen)
{
    Taos::Projects(client()).activity(m_projectId, 20)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen || !m_active)
            return;
        m_activityDone = true;
        m_activity = {};
        if (!r.ok()) {
            m_recentOutcome = refused(r.error) ? u"refused"_s : u"error"_s;
            m_recentError = refused(r.error) ? tr("You do not have access to this project, or it no longer exists.")
                                             : tr("Could not load what just happened. Check the connection to your home device and try again.");
        } else {
            const QJsonArray items = r.value.isArray() ? r.value.toArray() : r.value.toObject().value(u"items"_s).toArray();
            const bool shaped = r.value.isArray() || (r.value.isObject() && r.value.toObject().value(u"items"_s).isArray());
            if (!shaped) {
                m_recentOutcome = u"error"_s;
                m_recentError = tr("Could not read what just happened.");
            } else {
                m_activity = items;
                m_recentOutcome = items.isEmpty() ? u"empty"_s : u"ok"_s;
                m_recentError.clear();
            }
        }
        publishRecent();
    });
}

void OverviewPeople::publishPeople()
{
    if (!m_wantPeople || !m_statsDone)
        return;
    if (m_peopleOutcome != u"ok"_s && m_peopleOutcome != u"empty"_s) {
        if (!m_people.isEmpty()) {
            m_people.clear();
            Q_EMIT peopleChanged();
        }
        setPeopleState(m_peopleOutcome, m_peopleError);
        updateNamesNote();
        return;
    }
    if (!m_namesDone)
        return; // names and counts land together, so an id is never shown first
    if (m_peopleOutcome == u"empty"_s) {
        if (!m_people.isEmpty()) {
            m_people.clear();
            Q_EMIT peopleChanged();
        }
        setPeopleState(u"empty"_s, {});
        updateNamesNote();
        return;
    }

    QList<Person> rows;
    for (const QJsonValue &v : m_leaderboard) {
        const QJsonObject o = v.toObject();
        const QString actor = o.value(u"actor"_s).toString();
        if (actor.isEmpty())
            continue;
        Person p;
        p.name = memberName(actor);
        p.claimsText = countText(o.value(u"claims"_s), &p.claims);
        p.closesText = countText(o.value(u"closes"_s), &p.closes);
        if (o.value(u"total"_s).isDouble())
            p.total = o.value(u"total"_s).toInt();
        else if (o.value(u"claims"_s).isDouble() && o.value(u"closes"_s).isDouble())
            p.total = p.claims + p.closes;
        else
            p.total = -1;
        rows.append(p);
    }
    std::stable_sort(rows.begin(), rows.end(), [](const Person &a, const Person &b) { return a.total > b.total; });

    QVariantList out;
    for (const Person &p : rows) {
        out << QVariantMap{{u"name"_s, p.name}, {u"claims"_s, p.claims}, {u"closes"_s, p.closes},
                           {u"claimsText"_s, p.claimsText}, {u"closesText"_s, p.closesText}};
    }
    if (out.isEmpty()) {
        if (!m_people.isEmpty()) {
            m_people.clear();
            Q_EMIT peopleChanged();
        }
        setPeopleState(u"empty"_s, {});
        updateNamesNote();
        return;
    }
    if (out != m_people) {
        m_people = out;
        Q_EMIT peopleChanged();
    }
    setPeopleState(u"ready"_s, {});
    updateNamesNote();
}

void OverviewPeople::setCardTitles(const QVariantMap &titles)
{
    if (titles == m_titles)
        return;
    m_titles = titles;
    if (m_activityDone && m_namesDone)
        publishRecent();
}

void OverviewPeople::publishRecent()
{
    if (!m_wantRecent || !m_activityDone)
        return;
    if (m_recentOutcome != u"ok"_s && m_recentOutcome != u"empty"_s) {
        if (!m_recent.isEmpty()) {
            m_recent.clear();
            Q_EMIT recentChanged();
        }
        setRecentState(m_recentOutcome, m_recentError);
        updateNamesNote();
        return;
    }
    if (!m_namesDone)
        return;
    if (m_recentOutcome == u"empty"_s) {
        if (!m_recent.isEmpty()) {
            m_recent.clear();
            Q_EMIT recentChanged();
        }
        setRecentState(u"empty"_s, {});
        updateNamesNote();
        return;
    }

    QList<Event> rows;
    for (const QJsonValue &v : m_activity) {
        const QJsonObject o = v.toObject();
        Event e;
        e.at = o.value(u"created_at"_s).toDouble();
        e.actor = o.value(u"actor_id"_s).toString();
        e.kind = o.value(u"kind"_s).toString();
        const QJsonObject payload = o.value(u"payload"_s).toObject();
        e.cardId = payload.value(u"task_id"_s).toString();
        if (e.cardId.isEmpty())
            e.cardId = o.value(u"task_id"_s).toString();
        rows.append(e);
    }
    std::stable_sort(rows.begin(), rows.end(), [](const Event &a, const Event &b) { return a.at > b.at; });
    if (rows.size() > 20)
        rows.resize(20);

    QVariantList out;
    for (const Event &e : rows) {
        const QString name = memberName(e.actor);
        const QString word = Activity::kindToWord(e.kind);
        const QString title = e.cardId.isEmpty() ? QString() : m_titles.value(e.cardId).toString();
        const QString sentence = title.isEmpty() ? tr("%1 %2").arg(name, word) : tr("%1 %2 %3").arg(name, word, title);
        // A card id is enough. The title only fills the sentence, and the board may not know it yet.
        const bool opens = !e.cardId.isEmpty();
        out << QVariantMap{{u"sentence"_s, sentence}, {u"cardId"_s, e.cardId}, {u"opens"_s, opens},
                           {u"name"_s, name}, {u"kindWord"_s, word}, {u"title"_s, title}, {u"kind"_s, e.kind}};
    }
    if (out != m_recent) {
        m_recent = out;
        Q_EMIT recentChanged();
    }
    setRecentState(out.isEmpty() ? u"empty"_s : u"ready"_s, {});
    updateNamesNote();
}

} // namespace Taos::ProjectsApp

namespace {
void registerOverviewPeople() { Taos::ProjectsApp::OverviewPeople::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerOverviewPeople)
