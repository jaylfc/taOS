// SPDX-License-Identifier: AGPL-3.0-or-later
#include "activityengine.h"

#include <QCoreApplication>
#include <QJsonObject>
#include <QLocale>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>

#include "activitywords.h"
#include "taosqt/api.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp::Activity;

namespace {
QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

/// The next page limit: 100, 250, 500.
int nextStep(int current)
{
    if (current < 250)
        return 250;
    return ActivityEngine::MaxLimit;
}

void registerActivityTypes() { ActivityEngine::registerTypes(); }
} // namespace
Q_COREAPP_STARTUP_FUNCTION(registerActivityTypes)

ActivityEngine::ActivityEngine(QObject *parent) : QObject(parent)
{
    m_gap.setSingleShot(true);
    m_gap.setInterval(GapMs);
    connect(&m_gap, &QTimer::timeout, this, &ActivityEngine::pump);
    m_kindModel << QVariantMap{{u"kind"_s, QString()}, {u"word"_s, tr("All kinds")}};
    const QMap<QString, QString> &map = kindMap();
    for (auto it = map.constBegin(); it != map.constEnd(); ++it)
        m_kindModel << QVariantMap{{u"kind"_s, it.key()}, {u"word"_s, it.value()}};
    m_personModel << QVariantMap{{u"id"_s, QString()}, {u"name"_s, tr("Everyone")}};
}

ActivityEngine::~ActivityEngine() = default;

void ActivityEngine::registerTypes()
{
    qmlRegisterType<ActivityEngine>("Taos.Projects", 1, 0, "ActivityEngine");
}

Taos::Client *ActivityEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void ActivityEngine::setProjectId(const QString &id)
{
    if (m_projectId == id)
        return;
    const bool wasLoading = loading();
    m_projectId = id;
    ++m_gen;                       // whatever is on its way belongs to the old project
    m_inFlight = m_namesInFlight = m_namesLoaded = false;
    m_wanted = false;
    m_gap.stop();
    m_entries.clear();
    m_names.clear();
    m_alias.clear();
    m_askedNames.clear();
    m_limit = FirstLimit;
    m_filterPerson.clear();
    m_filterKind.clear();
    setErrorText({});
    Q_EMIT projectIdChanged();
    Q_EMIT limitChanged();
    Q_EMIT filterPersonChanged();
    Q_EMIT filterKindChanged();
    rebuild();
    if (wasLoading)
        Q_EMIT loadingChanged();
    if (m_active)
        changed();
}

void ActivityEngine::setActive(bool on)
{
    if (m_active == on)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    // Coming on screen asks once (the two seconds still apply): the board hears only card changes, so a member or
    // list entry logged while the tab was away shows now. On screen, only a change asks again.
    if (on)
        m_wanted = true;
    pump();
}

void ActivityEngine::setPersonId(const QString &id)
{
    if (m_personId == id)
        return;
    m_personId = id;
    Q_EMIT personIdChanged();
    m_askedNames.clear();
    if (m_namesLoaded && !m_namesInFlight)
        fetchNames();              // someone else signed in: the names are asked for again
    rebuild();
}

void ActivityEngine::setFilterPerson(const QString &id)
{
    if (m_filterPerson == id)
        return;
    m_filterPerson = id;
    Q_EMIT filterPersonChanged();
    rebuild();
}

void ActivityEngine::setFilterKind(const QString &kind)
{
    if (m_filterKind == kind)
        return;
    m_filterKind = kind;
    Q_EMIT filterKindChanged();
    rebuild();
}

void ActivityEngine::setErrorText(const QString &text)
{
    if (m_errorText == text)
        return;
    m_errorText = text;
    Q_EMIT errorTextChanged();
}

void ActivityEngine::fetch()
{
    m_wanted = true;
    if (!m_inFlight)
        m_gap.stop();              // the person asked: no need to wait for the two seconds
    pump();
}

void ActivityEngine::changed()
{
    m_wanted = true;
    pump();
}

void ActivityEngine::loadMore()
{
    if (m_limit >= MaxLimit)
        return;
    m_limit = nextStep(m_limit);
    Q_EMIT limitChanged();
    fetch();
}

void ActivityEngine::pump()
{
    if (!m_active || m_projectId.isEmpty() || !m_wanted || m_inFlight || m_gap.isActive())
        return;
    m_wanted = false;
    if (!m_namesLoaded && !m_namesInFlight)
        fetchNames();
    request();
}

void ActivityEngine::request()
{
    Taos::Client *c = client();
    if (!c) {
        setErrorText(tr("Activity is not available right now."));
        return;
    }
    const bool wasLoading = loading();
    m_inFlight = true;
    m_gap.start();
    if (!wasLoading)
        Q_EMIT loadingChanged();
    const int gen = m_gen;
    Taos::Projects(c).activity(m_projectId, m_limit)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;                // asked for a project that is no longer shown
        m_inFlight = false;
        if (!r.ok()) {
            setErrorText(r.error.userMessage());
        } else {
            setErrorText({});
            const QJsonArray items = r.value.isArray() ? r.value.toArray() : r.value.toObject().value(u"items"_s).toArray();
            onReply({{u"items"_s, items.toVariantList()}});
        }
        if (!loading())
            Q_EMIT loadingChanged();
        pump();                    // a change that came meanwhile asks once more
    });
}

void ActivityEngine::fetchNames()
{
    Taos::Client *c = client();
    if (!c || m_projectId.isEmpty())
        return;
    const bool wasLoading = loading();
    m_namesInFlight = true;
    if (!wasLoading)
        Q_EMIT loadingChanged();
    const int gen = m_gen;
    // the names as the Members panel has them: the project's members, named by the agent registry
    c->http(u"GET"_s, u"/api/projects/%1/members"_s.arg(enc(m_projectId)))->then(this, [this, gen, c](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        const QJsonArray members = r.ok() ? r.value.toObject().value(u"items"_s).toArray() : QJsonArray();
        c->http(u"GET"_s, u"/api/agents/registry"_s)->then(this, [this, gen, members](const Taos::Result &reg) {
            if (gen != m_gen)
                return;
            applyNames(members, reg.ok() ? reg.value.toArray() : QJsonArray());
            m_namesInFlight = false;
            m_namesLoaded = true;
            rebuild();
            if (!loading())
                Q_EMIT loadingChanged();
        });
    });
}

void ActivityEngine::applyNames(const QJsonArray &members, const QJsonArray &registry)
{
    m_names.clear();
    m_alias.clear();
    for (const QJsonValue &v : registry) {
        const QJsonObject o = v.toObject();
        const QString id = o.value(u"canonical_id"_s).toString();
        const QString handle = o.value(u"handle"_s).toString();
        const QString display = o.value(u"display_name"_s).toString();
        if (id.isEmpty())
            continue;
        m_names.insert(id, !display.isEmpty() ? display : !handle.isEmpty() ? handle : tr("Unknown"));
        if (!handle.isEmpty() && handle != id)
            m_alias.insert(handle, id);
    }
    for (const QJsonValue &v : members) {
        // no route gives the name of a member the registry does not know; an id is never shown
        const QString id = v.toObject().value(u"member_id"_s).toString();
        if (!id.isEmpty() && !m_names.contains(personKey(id)))
            m_names.insert(id, tr("A project member"));
    }
}

QString ActivityEngine::personKey(const QString &actorId) const { return m_alias.value(actorId, actorId); }

QString ActivityEngine::personName(const QString &actorId) const
{
    const QString key = personKey(actorId);
    if (!m_personId.isEmpty() && key == personKey(m_personId))
        return tr("You");
    const auto it = m_names.constFind(key);
    if (it != m_names.constEnd())
        return it.value();
    return tr("Unknown");
}

void ActivityEngine::onReply(const QVariantMap &reply)
{
    // {items: [{id, actor_id, kind, payload, created_at}, ...]}
    QList<Entry> entries;
    bool stranger = false;
    for (const QVariant &v : reply.value(u"items"_s).toList()) {
        const QVariantMap m = v.toMap();
        Entry e;
        e.time = QDateTime::fromSecsSinceEpoch(qint64(m.value(u"created_at"_s).toDouble()));
        e.day = e.time.date();     // a calendar day, also on the days the clocks change
        e.actorId = m.value(u"actor_id"_s).toString();
        e.kind = m.value(u"kind"_s).toString();
        e.cardId = m.value(u"payload"_s).toMap().value(u"task_id"_s).toString();
        if (m_namesLoaded && !m_names.contains(personKey(e.actorId)) && !m_askedNames.contains(e.actorId)) {
            m_askedNames.insert(e.actorId);
            stranger = true;
        }
        entries << e;
    }
    std::stable_sort(entries.begin(), entries.end(), [](const Entry &a, const Entry &b) { return a.time > b.time; });
    m_entries = entries;
    rebuild();
    if (stranger && !m_namesInFlight)
        fetchNames();              // someone new, a member added since: ask for the names once more
}

void ActivityEngine::rebuild()
{
    // Until the names have come, the rows wait: a row would read "Unknown" and then change under the eye.
    const bool waitForNames = m_namesInFlight && !m_namesLoaded;

    QVariantList people{QVariantMap{{u"id"_s, QString()}, {u"name"_s, tr("Everyone")}}};
    QSet<QString> seen;
    QVariantList known;
    for (const Entry &e : std::as_const(m_entries)) {
        const QString key = personKey(e.actorId);
        if (seen.contains(key))
            continue;
        seen.insert(key);
        known << QVariantMap{{u"id"_s, key}, {u"name"_s, personName(e.actorId)}};
    }
    std::sort(known.begin(), known.end(), [](const QVariant &a, const QVariant &b) {
        return a.toMap().value(u"name"_s).toString().compare(b.toMap().value(u"name"_s).toString(), Qt::CaseInsensitive) < 0;
    });
    people << known;
    if (people != m_personModel) {
        m_personModel = people;
        Q_EMIT personModelChanged();
    }

    QVariantList out;
    if (!waitForNames) {
        const QDate today = QDate::currentDate();
        QDate day;
        for (const Entry &e : std::as_const(m_entries)) {
            if (!m_filterPerson.isEmpty() && personKey(e.actorId) != m_filterPerson)
                continue;
            if (!m_filterKind.isEmpty() && e.kind != m_filterKind)
                continue;
            if (e.day != day) {
                day = e.day;
                const QString words = day == today ? tr("Today")
                                    : day == today.addDays(-1) ? tr("Yesterday")
                                    : QLocale().toString(day, day.year() == today.year() ? u"dddd d MMMM"_s : u"d MMMM yyyy"_s);
                out << QVariantMap{{u"day"_s, words}, {u"person"_s, QString()}, {u"kind"_s, QString()},
                                   {u"kindWord"_s, QString()}, {u"cardId"_s, QString()}};
            }
            out << QVariantMap{{u"day"_s, QString()}, {u"person"_s, personName(e.actorId)}, {u"kind"_s, e.kind},
                               {u"kindWord"_s, kindToWord(e.kind)}, {u"cardId"_s, e.cardId},
                               {u"at"_s, QLocale().toString(e.time.time(), QLocale::ShortFormat)}};
        }
    }
    if (out == m_rows && more() == m_more)
        return;                    // nothing new: the list is not rebuilt and keeps its place
    m_rows = out;
    m_more = more();
    Q_EMIT rowsChanged();
}
