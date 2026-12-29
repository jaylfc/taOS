// SPDX-License-Identifier: AGPL-3.0-or-later
#include "timelineengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QLocale>
#include <QSet>
#include <QTimer>
#include <QTimeZone>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>

#include "taosqt/api.h"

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

QDateTime localMidnight(const QDate &d, const QTimeZone &tz)
{
    return QDateTime(d, QTime(0, 0), tz);
}

/// The start of the period of `range` that holds `now`, in the person's own (local) time zone.
QDateTime periodStart(const QString &range, qint64 now)
{
    const QTimeZone tz = QTimeZone::systemTimeZone();
    const QDate d = QDateTime::fromSecsSinceEpoch(now, tz).date();
    if (range == QLatin1String("week"))
        return localMidnight(d.addDays(-((d.dayOfWeek() + 6) % 7)), tz);
    if (range == QLatin1String("month"))
        return localMidnight(QDate(d.year(), d.month(), 1), tz);
    if (range == QLatin1String("quarter"))
        return localMidnight(QDate(d.year(), (d.month() - 1) / 3 * 3 + 1, 1), tz);
    return localMidnight(d, tz);   // today
}

/// The start of the period `steps` periods away from the one that starts at `start` (calendar steps, so a
/// week that crosses a clock change is still seven local days).
QDateTime shiftPeriod(const QString &range, const QDateTime &start, int steps)
{
    const QTimeZone tz = QTimeZone::systemTimeZone();
    const QDate d = start.date();
    if (range == QLatin1String("week"))
        return localMidnight(d.addDays(7 * steps), tz);
    if (range == QLatin1String("month"))
        return localMidnight(d.addMonths(steps), tz);
    if (range == QLatin1String("quarter"))
        return localMidnight(d.addMonths(3 * steps), tz);
    return localMidnight(d.addDays(steps), tz);
}

/// The range the page shows, as seconds since the epoch. The start of day, week, month and quarter are
/// taken in the person's own (local) time zone; the current period runs from its start to now.
QVariantMap windowForRange(const QString &range, qint64 now)
{
    return {{u"start"_s, qint64(periodStart(range, now).toSecsSinceEpoch())}, {u"end"_s, now}};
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
    return QString();
}

/// A plain name for an assignee id, never a raw id. Empty or unknown -> "an unknown person".
QString whoText(const QString &id, const QVariantList &people)
{
    // never a raw id: a person the registry does not name is "an unknown person"
    const QString name = personName(id, people);
    if (name.isEmpty())
        return QCoreApplication::translate("TimelineEngine", "an unknown person");
    return name;
}

/// One moment in the person's own time zone: "Mon 14 Dec, 10:20".
QString fmtTime(double secs)
{
    if (secs <= 0.0)
        return QString();
    QDateTime dt = QDateTime::fromSecsSinceEpoch(qint64(secs), QTimeZone::systemTimeZone());
    return QLocale::system().toString(dt, QStringLiteral("ddd d MMM, HH:mm"));
}

/// A plain date: "14 Dec".
QString fmtDate(double secs)
{
    if (secs <= 0.0)
        return QString();
    QDateTime dt = QDateTime::fromSecsSinceEpoch(qint64(secs), QTimeZone::systemTimeZone());
    return QLocale::system().toString(dt, QStringLiteral("d MMM"));
}

/// A human line naming the range, e.g. "14 to 20 December": the whole period, from its first day to its last.
QString rangeTitleFor(const QString &range, qint64 start)
{
    const QTimeZone tz = QTimeZone::systemTimeZone();
    const QDateTime s = QDateTime::fromSecsSinceEpoch(start, tz);
    const QLocale &loc = QLocale::system();
    if (range == QLatin1String("today"))
        return loc.toString(s, QStringLiteral("dddd d MMMM"));
    if (range == QLatin1String("month"))
        return QCoreApplication::translate("TimelineEngine", "%1 %2")
            .arg(loc.monthName(s.date().month(), QLocale::LongFormat), QString::number(s.date().year()));
    const QDateTime e = shiftPeriod(range, s, 1).addDays(-1);
    if (range == QLatin1String("quarter")) {
        if (s.date().year() == e.date().year())
            return QCoreApplication::translate("TimelineEngine", "%1 to %2 %3")
                .arg(loc.monthName(s.date().month(), QLocale::LongFormat), loc.monthName(e.date().month(), QLocale::LongFormat),
                     QString::number(e.date().year()));
        return QCoreApplication::translate("TimelineEngine", "%1 %2 to %3 %4")
            .arg(loc.monthName(s.date().month(), QLocale::LongFormat), QString::number(s.date().year()),
                 loc.monthName(e.date().month(), QLocale::LongFormat), QString::number(e.date().year()));
    }
    const bool sameMonth = s.date().year() == e.date().year() && s.date().month() == e.date().month();
    if (sameMonth)
        return QCoreApplication::translate("TimelineEngine", "%1 to %2 %3").arg(QString::number(s.date().day()))
                                             .arg(QString::number(e.date().day()))
                                             .arg(loc.monthName(e.date().month(), QLocale::LongFormat));
    if (s.date().year() == e.date().year())
        return QCoreApplication::translate("TimelineEngine", "%1 %2 to %3 %4")
            .arg(QString::number(s.date().day()), loc.monthName(s.date().month(), QLocale::LongFormat),
                 QString::number(e.date().day()), loc.monthName(e.date().month(), QLocale::LongFormat));
    return QCoreApplication::translate("TimelineEngine", "%1 %2 %3 to %4 %5 %6")
        .arg(QString::number(s.date().day()), loc.monthName(s.date().month(), QLocale::LongFormat), QString::number(s.date().year()),
             QString::number(e.date().day()), loc.monthName(e.date().month(), QLocale::LongFormat), QString::number(e.date().year()));
}


// The rules of a row, in one place so the UI and the tests agree.
// fromText/toText are the short words the unit tests pin; startText/endText are the real dates and times
// a person reads. who/accessible are recomputed by setRowWords whenever the people arrive.
QVariantMap barOf(const QJsonObject &t, const QVariantMap &window, qint64 now, const QVariantList &people)
{
    const QString id = t.value(u"id"_s).toString();
    const QString title = t.value(u"title"_s).toString();
    const QString status = t.value(u"status"_s).toString();
    const QString assigneeId = t.value(u"assignee_id"_s).toString();
    const double created = num(t, "created_at");
    const double claimed = num(t, "claimed_at");
    const double closed = num(t, "closed_at");
    const bool open = status != QLatin1String("closed") && status != QLatin1String("cancelled");
    const bool hasClaim = claimed > 0.0;
    const bool hasClose = closed > 0.0;

    QVariantMap row;
    row[u"id"_s] = id;
    row[u"title"_s] = title;
    row[u"status"_s] = status;
    row[u"assignee_id"_s] = assigneeId;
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
    row[u"personKey"_s] = assigneeId.isEmpty() ? QStringLiteral("nobody") : assigneeId;
    // from: the claim when there was one, the created mark when the card was never claimed
    row[u"fromText"_s] = hasClaim ? QCoreApplication::translate("TimelineEngine", "claimed")
                                  : (created > 0.0 ? QCoreApplication::translate("TimelineEngine", "created")
                                                     : QCoreApplication::translate("TimelineEngine", "unknown"));
    // to: the close for a finished card, now for open work, nothing invented when there was no claim
    row[u"toText"_s] = hasClose ? QCoreApplication::translate("TimelineEngine", "closed")
                                : (open ? QCoreApplication::translate("TimelineEngine", "to now")
                                        : QCoreApplication::translate("TimelineEngine", "unknown"));
    // the real dates and times a person reads (will be updated by setRowWords when people arrive)
    row[u"startText"_s] = hasClaim ? fmtTime(claimed)
                                   : (created > 0.0 ? fmtTime(created)
                                                    : QCoreApplication::translate("TimelineEngine", "unknown"));
    row[u"endText"_s] = hasClose ? fmtTime(closed)
                                 : (open ? QCoreApplication::translate("TimelineEngine", "now")
                                         : QCoreApplication::translate("TimelineEngine", "unknown"));
    row[u"createdText"_s] = fmtDate(created);
    row[u"claimedText"_s] = hasClaim ? fmtTime(claimed) : QString();
    row[u"closedText"_s] = hasClose ? fmtTime(closed) : QString();
    row[u"start"_s] = hasClaim ? claimed : (created > 0.0 ? created : window.value(u"start"_s).toDouble());
    row[u"end"_s] = hasClose ? closed : (open ? double(now) : (created > 0.0 ? created : window.value(u"end"_s).toDouble()));

    const QString statusWord = status == QLatin1String("closed")
        ? QCoreApplication::translate("TimelineEngine", "closed")
        : (status == QLatin1String("cancelled") ? QCoreApplication::translate("TimelineEngine", "cancelled")
                                                : QCoreApplication::translate("TimelineEngine", "open"));
    return row;
}

/// Recompute the words that depend on the people (who, accessible) for every row. One place only.
void setRowWords(QVariantMap &row, const QVariantList &people)
{
    const QString assigneeId = row.value(u"assignee_id"_s).toString();
    const QString title = row.value(u"title"_s).toString();
    const bool hasBar = row.value(u"hasBar"_s).toBool();
    const QString status = row.value(u"status"_s).toString();
    const QString who = whoText(assigneeId, people);
    row[u"who"_s] = who;
    QString group = who;
    if (group == QCoreApplication::translate("TimelineEngine", "an unknown person"))
        group = QCoreApplication::translate("TimelineEngine", "Unknown person");
    row[u"groupName"_s] = assigneeId.isEmpty()
        ? QCoreApplication::translate("TimelineEngine", "Nobody")
        : group;
    const QString statusWord = status == QLatin1String("closed")
        ? QCoreApplication::translate("TimelineEngine", "closed")
        : (status == QLatin1String("cancelled") ? QCoreApplication::translate("TimelineEngine", "cancelled")
                                                : QCoreApplication::translate("TimelineEngine", "open"));
    QString accessible;
    if (!hasBar) {
        accessible = QCoreApplication::translate("TimelineEngine", "%1: %2. %3. never claimed, so no bar is drawn. %4.")
            .arg(title, who, row.value(u"startText"_s).toString(), statusWord);
    } else {
        accessible = QCoreApplication::translate("TimelineEngine", "%1: %2. %3 to %4. %5.")
            .arg(title, who, row.value(u"startText"_s).toString(), row.value(u"endText"_s).toString(), statusWord);
    }
    row[u"accessible"_s] = accessible;
    row[u"what"_s] = QCoreApplication::translate("TimelineEngine", "%1, %2, %3 to %4, %5")
        .arg(title, who, row.value(u"startText"_s).toString(), row.value(u"endText"_s).toString(), statusWord);
}
} // namespace

TimelineEngine::TimelineEngine(QObject *parent) : QObject(parent)
{
    showPeriod(periodStart(m_range, QDateTime::currentSecsSinceEpoch()));
}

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

/// Shows the period of the current range that starts at `start`. The current period ends at now; a past
/// period ends where the next one starts. The axis and the bars use this window.
void TimelineEngine::showPeriod(const QDateTime &start)
{
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    const QDateTime current = periodStart(m_range, now);
    const QDateTime from = start < current ? start : current;
    m_windowStart = from.toSecsSinceEpoch();
    // the axis runs over the whole period, as the title says; open bars and the now line use now
    m_windowEnd = shiftPeriod(m_range, from, 1).toSecsSinceEpoch();
    m_now = now;
    m_rangeTitle = rangeTitleFor(m_range, m_windowStart);
}

void TimelineEngine::setRange(const QString &r)
{
    if (!m_ranges.contains(r))
        return;
    const bool changed = r != m_range;
    m_range = r;
    // choosing a range, or pressing Today again, goes back to the current period
    showPeriod(periodStart(m_range, QDateTime::currentSecsSinceEpoch()));
    if (changed)
        Q_EMIT rangeChanged();
    Q_EMIT rangeStartChanged();
    Q_EMIT rangeEndChanged();
    Q_EMIT rangeTitleChanged();
    Q_EMIT nowChanged();
    if (m_active)
        load(QString(), 0);
}

void TimelineEngine::moveRange(int steps)
{
    if (steps == 0)
        return;
    const QTimeZone tz = QTimeZone::systemTimeZone();
    const QDateTime start = QDateTime::fromSecsSinceEpoch(m_windowStart, tz);
    const QDateTime target = shiftPeriod(m_range, start, steps > 0 ? 1 : -1);
    const QDateTime current = periodStart(m_range, QDateTime::currentSecsSinceEpoch());
    // never move past the current period
    if (steps > 0 && start >= current)
        return;
    showPeriod(target > current ? current : target);
    Q_EMIT rangeStartChanged();
    Q_EMIT rangeEndChanged();
    Q_EMIT rangeTitleChanged();
    Q_EMIT nowChanged();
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
    if (pages == 0 && m_rows.isEmpty())
        setState(u"loading"_s);   // a refresh keeps the rows on screen until the new ones arrive
    const QVariantMap window = {{u"start"_s, m_windowStart}, {u"end"_s, m_windowEnd}};
    // Without `before` the controller gives the OLDEST cards first, so paging back with `before` only
    // reaches older cards and never the newer ones. One read without a limit gives every card updated
    // since the start of the range; the cap is applied here.
    Q_UNUSED(after)
    Q_UNUSED(pages)
    const QUrl url(u"/api/projects/%1/tasks?updated_since=%2"_s.arg(enc(m_projectId), QString::number(m_windowStart)));
    m_now = QDateTime::currentSecsSinceEpoch();
    Q_EMIT nowChanged();
    client()->http(QStringLiteral("GET"), url.toString())->then(this, [this, gen, pages, window](const Taos::Result &r) {
        if (gen != m_gen)
            return;   // a person switched range or project while the answer was in flight
        if (!r.ok()) {
            if (pages == 0 && !m_rows.isEmpty() && m_state == QLatin1String("ready")) {
                // a failed refresh keeps the rows that were loaded and says so above them
                m_refreshFailed = true;
                m_error = errorWords(r.error);
                Q_EMIT stateChanged();
                return;
            }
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
        QJsonArray tasks = r.value.toObject().value(u"items"_s).toArray();
        const bool first = pages == 0;
        const bool overCap = tasks.size() > kPageSize * kMaxPages;
        if (overCap) {
            // keep the cards with the newest activity
            QList<QJsonObject> sorted;
            for (const QJsonValue &v : tasks)
                sorted << v.toObject();
            std::stable_sort(sorted.begin(), sorted.end(), [](const QJsonObject &a, const QJsonObject &b) {
                return a.value(u"updated_at"_s).toDouble() > b.value(u"updated_at"_s).toDouble();
            });
            tasks = QJsonArray();
            for (int i = 0; i < kPageSize * kMaxPages; ++i)
                tasks.append(sorted.at(i));
        }
        if (first) {
            m_refreshFailed = false;
            m_pages = 0;
            m_capped = false;
            m_hasMore = false;
            m_before.clear();
        }
        applyRows(tasks, window, first);
        m_pages = overCap ? kMaxPages : (tasks.size() + kPageSize - 1) / kPageSize;
        m_capped = overCap;
        // the controller's `before` is the id of a card: the next page is the cards just before the oldest one
        // of this page (rows come ordered by created_at, oldest first)
        if (!tasks.isEmpty()) {
            QJsonObject oldest = tasks.first().toObject();
            for (const QJsonValue &v : tasks) {
                const QJsonObject o = v.toObject();
                const double c = o.value(u"created_at"_s).toDouble();
                const double oc = oldest.value(u"created_at"_s).toDouble();
                if (c < oc || (c == oc && o.value(u"id"_s).toString() < oldest.value(u"id"_s).toString()))
                    oldest = o;
            }
            m_before = oldest.value(u"id"_s).toString();
        }
        m_hasMore = false;
        Q_EMIT rowsChanged();
        if (first) {
            // cards show at once; the names fill in when the people answer
            setState(u"ready"_s);
            fetchPeople();
        }
    });
}

void TimelineEngine::applyRows(const QJsonArray &tasks, const QVariantMap &window, bool first)
{
    QVariantList all = first ? QVariantList{} : m_rows;
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    QSet<QString> seen;
    for (const QVariant &v : all)
        seen.insert(v.toMap().value(u"id"_s).toString());
    for (const QJsonValue &v : tasks) {
        const QJsonObject t = v.toObject();
        const QString id = t.value(u"id"_s).toString();
        if (seen.contains(id))
            continue;
        // the answer holds every card touched since the range began, so also cards made after a past range
        const double made = num(t, "created_at") > 0.0 ? num(t, "created_at") : num(t, "claimed_at");
        if (made >= window.value(u"end"_s).toDouble())
            continue;
        seen.insert(id);
        QVariantMap row = barOf(t, window, now, m_people);
        setRowWords(row, m_people);
        all << QVariant::fromValue(row);
    }
    // newest activity first, then grouped so a section forms per person; Nobody (no assignee) sorts last
    std::stable_sort(all.begin(), all.end(), [](const QVariant &a, const QVariant &b) {
        const QVariantMap &ma = a.toMap();
        const QVariantMap &mb = b.toMap();
        const QString ka = ma.value(u"personKey"_s).toString();
        const QString kb = mb.value(u"personKey"_s).toString();
        if (ka != kb) {
            // "nobody" must sort after any assignee id
            if (ka == QStringLiteral("nobody")) return false;
            if (kb == QStringLiteral("nobody")) return true;
            return ka < kb;
        }
        return ma.value(u"updated"_s).toDouble() > mb.value(u"updated"_s).toDouble();
    });
    // count how many cards each person holds
    QHash<QString, int> counts;
    for (const QVariant &v : all)
        counts[v.toMap().value(u"personKey"_s).toString()]++;
    for (QVariant &v : all) {
        QVariantMap m = v.toMap();
        m[u"groupCount"_s] = counts.value(m.value(u"personKey"_s).toString());
        v = QVariant::fromValue(m);
    }
    m_rows = all;
    Q_EMIT rowsChanged();
}

void TimelineEngine::fetchPeople()
{
    const int gen = ++m_peopleGen;
    client()->http(u"GET"_s, u"/api/agents/registry"_s)
        ->then(this, [this, gen](const Taos::Result &r) {
            if (gen != m_peopleGen)
                return;
            if (!r.ok())
                return;   // keep the names already known
            QVariantList people;
            {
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
                setRowWords(m, m_people);
                rebuilt << m;
            }
            m_rows = rebuilt;
            Q_EMIT rowsChanged();
        });
}

QVariantMap TimelineEngine::windowFor(const QString &range, qint64 now) { return windowForRange(range, now); }

QVariantList TimelineEngine::bars(const QJsonArray &tasks, const QVariantMap &window, qint64 now)
{
    QVariantList out;
    for (const QJsonValue &v : tasks) {
        QVariantMap row = barOf(v.toObject(), window, now, {});
        setRowWords(row, {});
        out << QVariant::fromValue(row);
    }
    return out;
}

QString TimelineEngine::cappedText() const
{
    if (!m_capped)
        return QString();
    return QCoreApplication::translate("TimelineEngine", "This range has more than %1 cards. Showing the %1 with the newest activity.")
        .arg(kPageSize * kMaxPages);
}

} // namespace Taos::ProjectsApp
