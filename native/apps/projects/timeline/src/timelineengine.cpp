// SPDX-License-Identifier: AGPL-3.0-or-later
#include "timelineengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QTimer>
#include <QTimeZone>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
constexpr int kPageSize = 100;      // the controller's page, one request at a time
constexpr int kMaxPages = 20;       // 20 * 100 = 2000 cards: the stated cap

QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

QString errorWords(const Taos::Error &e)
{
    QString m = e.message().trimmed();
    if (m.isEmpty() || e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server)
        return e.userMessage();
    m[0] = m[0].toUpper();
    if (!m.endsWith(u'.'))
        m += u'.';
    return m;
}

double num(const QJsonObject &o, const char *key)
{
    const QJsonValue v = o.value(QLatin1StringView(key));
    return v.isDouble() ? v.toDouble() : 0.0;
}

QDateTime stamp(double secs)
{
    return QDateTime::fromSecsSinceEpoch(qint64(secs));
}

/// The range the page shows, as seconds since the epoch. Today is the day from 00:00 to now.
QVariantMap windowForRange(const QString &range, qint64 now)
{
    const QDateTime day(QDateTime::fromSecsSinceEpoch(now, QTimeZone::UTC).date(), QTime(0, 0), QTimeZone::UTC);
    if (range == QLatin1String("today"))
        return {{u"start"_s, qint64(day.toSecsSinceEpoch())}, {u"end"_s, now}};
    qint64 start;
    if (range == QLatin1String("week")) {
        const int dow = day.date().dayOfWeek();
        start = qint64(day.addDays(-((dow + 6) % 7)).toSecsSinceEpoch());
    }
    else if (range == QLatin1String("month"))
        start = qint64(QDateTime(QDate(day.date().year(), day.date().month(), 1), QTime(0, 0), QTimeZone::UTC).toSecsSinceEpoch());
    else if (range == QLatin1String("quarter"))
        start = qint64(QDateTime(QDate(day.date().year(), (day.date().month() - 1) / 3 * 3 + 1, 1), QTime(0, 0), QTimeZone::UTC).toSecsSinceEpoch());
    else
        start = qint64(day.addDays(-6).toSecsSinceEpoch());
    return {{u"start"_s, start}, {u"end"_s, now}};
}

QString personName(const QString &id, const QVariantList &people)
{
    if (id.isEmpty())
        return QString();
    for (const QVariant &v : people) {
        const QVariantMap p = v.toMap();
        if (p.value(u"id"_s).toString() == id) {
            const QString name = p.value(u"name"_s).toString().trimmed();
            return name.isEmpty() ? QString() : name;
        }
    }
    return QStringLiteral("unknown");
}

/// A plain name for an assignee id, never a raw id. Empty or unknown -> "an unknown person".
QString whoText(const QString &id, const QVariantList &people)
{
    if (id.isEmpty())
        return QStringLiteral("an unknown person");
    const QString name = personName(id, people);
    return name == QStringLiteral("unknown") ? QStringLiteral("an unknown person") : name;
}

// The rules of a row, in one place so the UI and the tests agree.
QVariantMap barOf(const QJsonObject &t, const QVariantMap &window, qint64 now, const QVariantList &people)
{
    const QString id = t.value(u"id"_s).toString();
    const QString title = t.value(u"title"_s).toString();
    const QString status = t.value(u"status"_s).toString();
    const QString assigneeId = t.value(u"assignee_id"_s).toString();
    const QString who = whoText(assigneeId, people);
    const double created = num(t, "created_at");
    const double claimed = num(t, "claimed_at");
    const double closed = num(t, "closed_at");
    const bool open = status != QLatin1String("closed") && status != QLatin1String("cancelled");
    const bool hasClaim = claimed > 0.0;
    const bool hasClose = closed > 0.0;

    QVariantMap row;
    row[u"id"_s] = id;
    row[u"title"_s] = title;
    row[u"assignee_id"_s] = assigneeId;
    row[u"who"_s] = who;
    row[u"created"_s] = created;
    row[u"claimed"_s] = claimed;
    row[u"closed"_s] = closed;
    row[u"updated"_s] = qMax(qMax(claimed, closed), created);   // newest activity, for sorting
    row[u"isOpen"_s] = open;
    const bool hasBar = hasClaim && (open || hasClose);
    row[u"hasBar"_s] = hasBar;
    row[u"createdMark"_s] = created > 0.0;
    row[u"claimMark"_s] = hasClaim;
    row[u"closeMark"_s] = hasClose;
    // from: the claim when there was one, the created mark when the card was never claimed
    row[u"fromText"_s] = hasClaim ? QStringLiteral("claimed") : (created > 0.0 ? QStringLiteral("created") : QStringLiteral("unknown"));
    // to: the close for a finished card, now for open work, nothing invented when there was no claim
    row[u"toText"_s] = hasClose ? QStringLiteral("closed") : (open ? QStringLiteral("to now") : QStringLiteral("unknown"));
    row[u"start"_s] = hasClaim ? claimed : (created > 0.0 ? created : window.value(u"start"_s).toDouble());
    row[u"end"_s] = hasClose ? closed : (open ? double(now) : (created > 0.0 ? created : window.value(u"end"_s).toDouble()));
    row[u"createdText"_s] = created > 0.0 ? stamp(created).toString(QStringLiteral("d MMM yyyy")) : QStringLiteral("unknown");
    row[u"claimedText"_s] = hasClaim ? stamp(claimed).toString(QStringLiteral("d MMM yyyy")) : QString();
    row[u"closedText"_s] = hasClose ? stamp(closed).toString(QStringLiteral("d MMM yyyy")) : QString();

    const QString startWords = hasClaim
        ? QStringLiteral("claimed on ") + row[u"claimedText"_s].toString()
        : QStringLiteral("created on ") + row[u"createdText"_s].toString();
    const QString endWords = hasClose
        ? QStringLiteral("closed on ") + row[u"closedText"_s].toString()
        : (open ? QStringLiteral("open, running to now") : QStringLiteral("unknown"));
    const QString what = QStringLiteral("%1, %2, %3 to %4, %5").arg(title, who, startWords, endWords, status);
    row[u"what"_s] = what;

    // one line for a person or a screen reader; a never-claimed card says so, no invented bar
    QString accessible;
    if (!hasBar) {
        accessible = QStringLiteral("%1: %2. %3. never claimed, so no bar is drawn. %4.")
            .arg(title, who, startWords,
                 status == QLatin1String("closed") ? QStringLiteral("closed") : QStringLiteral("open"));
    } else {
        accessible = QStringLiteral("%1: %2. %3 to %4. %5.")
            .arg(title, who, startWords, endWords,
                 status == QLatin1String("closed") ? QStringLiteral("closed") : QStringLiteral("open"));
    }
    row[u"accessible"_s] = accessible;
    return row;
}
} // namespace

TimelineEngine::TimelineEngine(QObject *parent) : QObject(parent) {}

void TimelineEngine::registerTypes() { qmlRegisterType<TimelineEngine>("Taos.Projects", 1, 0, "TimelineEngine"); }

namespace {
void registerTimelineTypes() { Taos::ProjectsApp::TimelineEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerTimelineTypes)

Taos::Client *TimelineEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void TimelineEngine::setState(const QString &s, const QString &err)
{
    if (s == m_state && err == m_error)
        return;
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void TimelineEngine::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    m_projectId = id;
    ++m_gen;
    m_rows.clear();
    m_selectedId.clear();
    m_pages = 0;
    m_capped = false;
    m_hasMore = false;
    m_before.clear();
    m_firstLoadDone = false;
    Q_EMIT rowsChanged();
    Q_EMIT selectedChanged();
    setState(id.isEmpty() ? QStringLiteral("error") : QStringLiteral("loading"));
    if (m_active && !id.isEmpty())
        refresh();
}

void TimelineEngine::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT activeChanged();
    if (on && !m_projectId.isEmpty() && client())
        refresh();
}

void TimelineEngine::setRange(const QString &r)
{
    if (!m_ranges.contains(r) || r == m_range)
        return;
    m_range = r;
    Q_EMIT rangeChanged();
    if (m_active)
        load(QString(), 0);
}

void TimelineEngine::moveRange(int steps)
{
    const int idx = m_ranges.indexOf(m_range);
    const int next = (idx + steps + m_ranges.size()) % m_ranges.size();
    const QString target = m_ranges.at(next).toString();
    if (target == m_range)
        return;
    m_range = target;
    Q_EMIT rangeChanged();
    if (m_active)
        load(QString(), 0);
}

QVariantList TimelineEngine::ranges() const { return m_ranges; }

void TimelineEngine::setNarrow(bool on)
{
    if (on == m_narrow)
        return;
    m_narrow = on;
    Q_EMIT narrowChanged();
}

QVariantMap TimelineEngine::selected() const
{
    for (const QVariant &v : m_rows)
        if (v.toMap().value(u"id"_s).toString() == m_selectedId)
            return v.toMap();
    return {};
}

void TimelineEngine::select(const QString &id)
{
    if (id == m_selectedId)
        return;
    m_selectedId = id;
    Q_EMIT selectedChanged();
}

void TimelineEngine::clearSelection()
{
    if (m_selectedId.isEmpty())
        return;
    m_selectedId.clear();
    Q_EMIT selectedChanged();
}

void TimelineEngine::refresh()
{
    if (m_projectId.isEmpty() || !client() || !m_active)
        return;
    load(QString(), 0);
}

void TimelineEngine::nextPage()
{
    if (m_capped || !m_hasMore)
        return;
    load(m_before, m_pages);
}

void TimelineEngine::load(const QString &after, int pages)
{
    if (!m_active)
        return;
    const int gen = ++m_gen;
    if (pages == 0) {
        m_rows.clear();
        m_pages = 0;
        m_capped = false;
        m_hasMore = false;
        m_before.clear();
        m_firstLoadDone = false;
        setState(u"loading"_s);
        Q_EMIT rowsChanged();
    }
    const QVariantMap window = windowForRange(m_range, QDateTime::currentSecsSinceEpoch());
    const QUrl url(u"/api/projects/%1/tasks?updated_since=%2&limit=%3"_s
                       .arg(enc(m_projectId),
                            QString::number(window.value(u"start"_s).toLongLong()),
                            QString::number(kPageSize))
                   + (after.isEmpty() ? QString() : QStringLiteral("&before=%1").arg(after)));
    client()->http(QStringLiteral("GET"), url.toString())->then(this, [this, gen, pages, window](const Taos::Result &r) {
        if (gen != m_gen)
            return;   // a person switched range or project while the answer was in flight
        if (!r.ok()) {
            m_pages = pages;
            m_capped = false;
            m_hasMore = false;
            if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                setState(u"refused"_s, errorWords(r.error));
            else
                setState(u"error"_s, errorWords(r.error));
            Q_EMIT rowsChanged();
            return;
        }
        const QJsonArray tasks = r.value.toObject().value(u"items"_s).toArray();
        const bool first = pages == 0;
        applyRows(tasks, window, first);
        m_pages = pages + 1;
        m_capped = m_pages >= kMaxPages;
        m_before = tasks.isEmpty() ? QString() : QString::number(tasks.last().toObject().value(u"updated_at"_s).toDouble());
        const bool full = tasks.size() == kPageSize;
        m_hasMore = full && !m_capped;
        Q_EMIT rowsChanged();
        if (first)
            fetchPeople();
        if (m_hasMore && !m_capped)
            QTimer::singleShot(0, this, &TimelineEngine::nextPage);
    });
}

void TimelineEngine::applyRows(const QJsonArray &tasks, const QVariantMap &window, bool first)
{
    QVariantList all = first ? QVariantList{} : m_rows;
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    for (const QJsonValue &v : tasks)
        all << QVariant::fromValue(barOf(v.toObject(), window, now, m_people));
    // newest activity first
    std::stable_sort(all.begin(), all.end(), [](const QVariant &a, const QVariant &b) {
        return a.toMap().value(u"updated"_s).toDouble() > b.toMap().value(u"updated"_s).toDouble();
    });
    m_rows = all;
    bool selectionChanged = false;
    if (m_selectedId.isEmpty() && !m_rows.isEmpty()) {
        m_selectedId = m_rows.first().toMap().value(u"id"_s).toString();
        selectionChanged = true;
    } else if (!m_selectedId.isEmpty()) {
        const bool stillThere = std::any_of(m_rows.cbegin(), m_rows.cend(), [this](const QVariant &v) {
            return v.toMap().value(u"id"_s).toString() == m_selectedId;
        });
        if (!stillThere) {
            m_selectedId = m_rows.isEmpty() ? QString() : m_rows.first().toMap().value(u"id"_s).toString();
            selectionChanged = true;
        }
    }
    Q_EMIT rowsChanged();
    if (selectionChanged)
        Q_EMIT selectedChanged();
}

void TimelineEngine::fetchPeople()
{
    const int gen = ++m_peopleGen;
    client()->http(u"GET"_s, u"/api/agents/registry"_s)
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_peopleGen)
                return;
            QVariantList people;
            if (r.ok()) {
                for (const QJsonValue &v : r.value.toArray()) {
                    const QJsonObject o = v.toObject();
                    const QString canonical = o.value(u"canonical_id"_s).toString();
                    const QString handle = o.value(u"handle"_s).toString();
                    const QString display = o.value(u"display_name"_s).toString().trimmed();
                    const QString name = display.isEmpty() ? handle : display;
                    if (name.isEmpty())
                        continue;
                    if (!canonical.isEmpty())
                        people << QVariantMap{{u"id"_s, canonical}, {u"name"_s, name}};
                    if (!handle.isEmpty() && handle != canonical)
                        people << QVariantMap{{u"id"_s, handle}, {u"name"_s, name}};
                }
            }
            m_people = people;
            QVariantList rebuilt;
            rebuilt.reserve(m_rows.size());
            for (const QVariant &row : m_rows) {
                QVariantMap m = row.toMap();
                const QString who = whoText(m.value(u"assignee_id"_s).toString(), m_people);
                m[u"who"_s] = who;
                // refresh the accessible line now that we know the name
                const QString startWords = m.value(u"claimed"_s).toDouble() > 0.0
                    ? QStringLiteral("claimed on ") + m.value(u"claimedText"_s).toString()
                    : QStringLiteral("created on ") + m.value(u"createdText"_s).toString();
                const bool hasBar = m.value(u"hasBar"_s).toBool();
                const bool open = m.value(u"isOpen"_s).toBool();
                const bool hasClose = m.value(u"closed"_s).toDouble() > 0.0;
                const QString endWords = hasClose
                    ? QStringLiteral("closed on ") + m.value(u"closedText"_s).toString()
                    : (open ? QStringLiteral("open, running to now") : QStringLiteral("unknown"));
                QString accessible;
                if (!hasBar) {
                    accessible = QStringLiteral("%1: %2. %3. never claimed, so no bar is drawn. %4.")
                        .arg(m.value(u"title"_s).toString(), who, startWords,
                             hasClose ? QStringLiteral("closed") : QStringLiteral("open"));
                } else {
                    accessible = QStringLiteral("%1: %2. %3 to %4. %5.")
                        .arg(m.value(u"title"_s).toString(), who, startWords, endWords,
                             hasClose ? QStringLiteral("closed") : QStringLiteral("open"));
                }
                m[u"accessible"_s] = accessible;
                rebuilt << m;
            }
            m_rows = rebuilt;
            Q_EMIT rowsChanged();
            if (!m_firstLoadDone) {
                m_firstLoadDone = true;
                setState(u"ready"_s);
            }
        });
}

QVariantMap TimelineEngine::windowFor(const QString &range, qint64 now) { return windowForRange(range, now); }

QVariantList TimelineEngine::bars(const QJsonArray &tasks, const QVariantMap &window, qint64 now)
{
    QVariantList out;
    for (const QJsonValue &v : tasks)
        out << QVariant::fromValue(barOf(v.toObject(), window, now, {}));
    return out;
}

QString TimelineEngine::cappedText() const
{
    if (!m_capped)
        return QString();
    return QStringLiteral("More cards may be in this range. Showing the first %1 pages.").arg(m_pages);
}

} // namespace Taos::ProjectsApp
