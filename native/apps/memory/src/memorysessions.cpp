// SPDX-License-Identifier: AGPL-3.0-or-later
// Sessions: a day, a search, and one session read event by event.
#include <QJsonArray>
#include <QJsonDocument>
#include <QTimeZone>

#include "memoryengine.h"
#include "memorywords.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
constexpr int kSearchLimit = 20, kLineLimit = 100, kTextLimit = 4000;

QString str(const QJsonObject &o, const char *key) { return o.value(QLatin1StringView(key)).toString(); }

QString span(const QJsonObject &s)
{
    const QString a = str(s, "start_str"), b = str(s, "end_str");
    if (a.isEmpty())
        return b.isEmpty() ? QString() : b + u" UTC"_s;
    return (b.isEmpty() ? a : MemoryEngine::tr("%1 to %2").arg(a, b)) + u" UTC"_s;
}
} // namespace

void MemoryEngine::showDay(const QString &date)
{
    if (!client() || !Words::date(date).isValid())
        return;
    if (date != m_date)
        m_day = {{}, false, false, {}, m_day.seq}; // another day's rows are not this day's
    m_date = date;
    m_query.clear();
    m_open = 0;
    load(m_day, u"memory.sessions_on"_s, {{u"date"_s, date}});
    Q_EMIT changed();
}

void MemoryEngine::search(const QString &text)
{
    const QString q = text.trimmed();
    if (!client())
        return;
    if (q.isEmpty())
        return clearSearch();
    m_query = q;
    m_open = 0;
    m_found = {{}, false, false, {}, m_found.seq};
    load(m_found, u"memory.search"_s, {{u"query"_s, q}});
    Q_EMIT changed();
}

void MemoryEngine::clearSearch()
{
    m_query.clear();
    ++m_found.seq;
    m_found.loading = false;
    Q_EMIT changed();
}

void MemoryEngine::openSession(int id)
{
    if (!client() || id <= 0)
        return;
    m_open = id;
    m_lines = {{}, false, false, {}, m_lines.seq};
    load(m_lines, u"memory.session"_s, {{u"id"_s, id}});
    Q_EMIT changed();
}

void MemoryEngine::closeSession()
{
    m_open = 0;
    Q_EMIT changed();
}

QVariantMap MemoryEngine::sessionsView() const
{
    const bool searching = !m_query.isEmpty();
    const Read &read = searching ? m_found : m_day;
    const QDate now = Words::today();
    QVariantList rows;
    for (const QJsonValue &v : read.value.toArray()) {
        const QJsonObject s = v.toObject();
        const QString when = span(s);
        rows << QVariantMap{
            {u"id"_s, s.value(u"id"_s).toInt()},
            {u"title"_s, Words::masked(str(s, "topic"))},
            {u"detail"_s, Words::masked(str(s, "description"))},
            {u"category"_s, str(s, "category")},
            {u"when"_s, searching ? Words::day(Words::date(str(s, "date")), now) + u", "_s + when : when}};
    }
    const QString heading = searching ? Words::plural(rows.size(), tr("match"), tr("matches"))
                                      : Words::day(Words::date(m_date), now);
    return {{u"date"_s, m_date},
            {u"today"_s, now.toString(Qt::ISODate)},
            {u"heading"_s, searching && !read.loaded ? tr("Search") : heading},
            {u"query"_s, m_query},
            {u"loading"_s, read.loading},
            {u"loaded"_s, read.loaded},
            {u"error"_s, read.error},
            {u"rows"_s, rows},
            {u"note"_s, searching && rows.size() >= kSearchLimit ? tr("The first %1 matches are shown.").arg(kSearchLimit)
                                                                 : QString()}};
}

QVariantMap MemoryEngine::reader() const
{
    if (m_open <= 0)
        return {{u"open"_s, false}};
    const QJsonObject s = m_lines.object();
    QVariantList events;
    const QJsonArray lines = s.value(u"archive_lines"_s).toArray();
    for (const QJsonValue &v : lines) {
        const QJsonObject e = QJsonDocument::fromJson(v.toString().toUtf8()).object();
        const QJsonObject data = e.value(u"data"_s).toObject();
        const QString kind = Words::title(str(e, "event_type"));
        const QString agent = str(e, "agent_name");
        QString text;
        for (const char *key : {"content", "text", "msg", "query", "body"})
            if (text.isEmpty())
                text = str(data, key);
        if (text.isEmpty())
            text = str(e, "summary");
        if (text.isEmpty()) // a line this version does not know: say so, never show it raw
            text = tr("Nothing readable in this event.");
        text = Words::masked(text);
        if (text.size() > kTextLimit)
            text = text.left(kTextLimit) + u"..."_s;
        const double at = e.value(u"timestamp"_s).toDouble();
        events << QVariantMap{
            {u"who"_s, agent.isEmpty() ? (kind.isEmpty() ? tr("Event") : kind)
                                       : agentRow(agentObject(agent)).value(u"title"_s).toString()},
            {u"agent"_s, agent},
            {u"time"_s, at > 0 ? QDateTime::fromSecsSinceEpoch(qint64(at), QTimeZone::UTC).toString(u"HH:mm"_s)
                               : QString()},
            {u"text"_s, text}};
    }
    QStringList meta{Words::day(Words::date(str(s, "date")), Words::today()), span(s), str(s, "duration_str")};
    meta.removeAll(QString());
    return {{u"open"_s, true},
            {u"id"_s, m_open},
            {u"loading"_s, m_lines.loading},
            {u"loaded"_s, m_lines.loaded},
            {u"error"_s, m_lines.error},
            {u"title"_s, Words::masked(str(s, "topic"))},
            {u"meta"_s, meta.join(u", "_s)},
            {u"description"_s, Words::masked(str(s, "description"))},
            {u"category"_s, str(s, "category")},
            {u"events"_s, events},
            {u"note"_s, lines.size() >= kLineLimit ? tr("Only the first %1 events are shown.").arg(kLineLimit)
                                                   : QString()}};
}

} // namespace Taos::Apps
