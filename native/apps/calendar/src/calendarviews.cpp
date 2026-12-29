// SPDX-License-Identifier: AGPL-3.0-or-later
// The loaded events as the views need them.
#include "calendarengine.h"

#include <QColor>
#include <QtMath>
#include <algorithm>

#include "callayout.h"
#include "caltime.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
/// The stored colour as one of the theme's named hues (Look.hue), so it reads in light and dark.
QString hueName(const QString &stored)
{
    const QColor c(stored);
    if (!c.isValid() || c.hsvSaturationF() < 0.2)
        return u"grey"_s;
    const int h = c.hsvHue();
    if (h < 15 || h >= 345)
        return u"red"_s;
    if (h < 45)
        return c.valueF() < 0.6 ? u"brown"_s : u"orange"_s;
    if (h < 70)
        return u"yellow"_s;
    if (h < 165)
        return u"green"_s;
    if (h < 200)
        return u"teal"_s;
    if (h < 245)
        return u"blue"_s;
    if (h < 295)
        return u"purple"_s;
    return u"pink"_s;
}
}

QString CalendarEngine::keyOf(const QJsonObject &e)
{
    const QString id = e.value("id"_L1).toString();
    const QString name = e.value("recurrence_id"_L1).toString();
    if (name.isEmpty() || !e.value("parent_id"_L1).toString().isEmpty())
        return id;
    return id + u'.' + name.left(10).remove(u'-');
}

qint64 CalendarEngine::startOf(const QJsonObject &e) const
{
    if (e.value("all_day"_L1).toBool())
        return cal::dayStart(firstDayOf(e), m_zone);
    return cal::parseIso(e.value("start"_L1).toString());
}

qint64 CalendarEngine::endOf(const QJsonObject &e) const
{
    if (e.value("all_day"_L1).toBool())
        return cal::dayStart(afterDayOf(e), m_zone);
    return cal::parseIso(e.value("end"_L1).toString());
}

QDate CalendarEngine::firstDayOf(const QJsonObject &e) const
{
    if (e.value("all_day"_L1).toBool())
        return QDate::fromString(e.value("start"_L1).toString(), Qt::ISODate);
    return QDateTime::fromMSecsSinceEpoch(startOf(e), m_zone).date();
}

QDate CalendarEngine::afterDayOf(const QJsonObject &e) const
{
    if (e.value("all_day"_L1).toBool())
        return QDate::fromString(e.value("end"_L1).toString(), Qt::ISODate);
    const qint64 end = std::max(startOf(e), endOf(e) - 1);
    return QDateTime::fromMSecsSinceEpoch(end, m_zone).date().addDays(1);
}

QString CalendarEngine::timeText(qint64 ms) const
{
    const QTime t = QDateTime::fromMSecsSinceEpoch(ms, m_zone).time();
    return showTime(t.toString(u"HH:mm"_s));
}

QString CalendarEngine::rangeText(const QJsonObject &e) const
{
    if (e.value("all_day"_L1).toBool())
        return tr("All day");
    return timeText(startOf(e)) + u" - "_s + timeText(endOf(e));
}

QJsonObject CalendarEngine::calendarRow(const QString &id) const
{
    for (const QJsonValue &v : m_calendars)
        if (v.toObject().value("id"_L1).toString() == id)
            return v.toObject();
    return {};
}

QString CalendarEngine::hueOf(const QString &calendarId) const
{
    return hueName(calendarRow(calendarId).value("color"_L1).toString());
}

QString CalendarEngine::person(const QJsonObject &e) const
{
    const QJsonArray people = e.value("attendees"_L1).toArray();
    if (people.isEmpty())
        return {};
    const QJsonObject p = people.first().toObject();
    QString name = p.value("name"_L1).toString();
    if (name.isEmpty())
        name = p.value("email"_L1).toString();
    return people.size() == 1 ? name : tr("%1 and %2 more").arg(name).arg(people.size() - 1);
}

QList<QJsonObject> CalendarEngine::shownEvents() const
{
    QList<QJsonObject> out;
    QSet<QString> seen;
    for (const QJsonArray &rows : {m_events, m_extra}) {
        for (const QJsonValue &v : rows) {
            const QJsonObject e = v.toObject();
            const QString key = keyOf(e);
            if (seen.contains(key) || m_hidden.contains(e.value("calendar_id"_L1).toString()))
                continue;
            seen.insert(key);
            out.append(e);
        }
    }
    std::stable_sort(out.begin(), out.end(), [this](const QJsonObject &a, const QJsonObject &b) {
        const qint64 x = startOf(a), y = startOf(b);
        return x != y ? x < y : a.value("title"_L1).toString() < b.value("title"_L1).toString();
    });
    return out;
}

QJsonObject CalendarEngine::eventFor(const QString &key) const
{
    for (const QJsonArray &rows : {m_events, m_extra})
        for (const QJsonValue &v : rows)
            if (keyOf(v.toObject()) == key)
                return v.toObject();
    return {};
}

void CalendarEngine::rebuild()
{
    const QDate today = todayDate();
    const int weekStart = m_locale.firstDayOfWeek();
    const auto weekOf = [weekStart](const QDate &d) { return d.addDays(-((d.dayOfWeek() - weekStart + 7) % 7)); };
    QDate first, after;
    rangeFor(&first, &after);
    const QList<QJsonObject> events = shownEvents();

    const auto base = [this](const QJsonObject &e, const QDate &day) {
        const QString who = person(e);
        const QString title = e.value("title"_L1).toString();
        const bool repeats = !e.value("rrule"_L1).toString().isEmpty() || !e.value("parent_id"_L1).toString().isEmpty();
        QString name = title + u' ' + (e.value("all_day"_L1).toBool() ? tr("all day")
                                                                      : rangeText(e).remove(u' '))
                     + u' ' + m_locale.dayName(day.dayOfWeek());
        if (!who.isEmpty())
            name += u' ' + who;
        if (repeats)
            name += u", "_s + tr("repeats");
        return QJsonObject{{u"key"_s, keyOf(e)}, {u"title"_s, title}, {u"time"_s, rangeText(e)},
                           {u"person"_s, who}, {u"hue"_s, hueOf(e.value("calendar_id"_L1).toString())},
                           {u"name"_s, name}, {u"repeats"_s, repeats}, {u"place"_s, e.value("location"_L1).toString()}};
    };
    const auto dayName = [this](const QDate &d) { return m_locale.toString(d, u"dddd d MMMM"_s); };

    // the columns of the time grid: one day, or a week (the phone's strip always has the week)
    QList<QDate> columns;
    if (m_view == "day"_L1)
        columns = {m_anchor};
    else
        for (int i = 0; i < 7; ++i)
            columns.append(weekOf(m_anchor).addDays(i));
    const QList<cal::HourRow> rows = cal::rowsFor(columns, m_zone);
    m_hourLabels.clear();
    for (const cal::HourRow &r : rows)
        m_hourLabels << showTime(QTime(r.hour, 0).toString(u"HH:mm"_s));

    QJsonArray days;
    for (int i = 0; i < columns.size(); ++i) {
        const QDate d = columns.at(i);
        QJsonArray missing; // rows that are no hour of this day (the clocks change)
        for (int r = 0; r < rows.size(); ++r)
            if (!cal::hasRow(d, rows.at(r), m_zone))
                missing.append(r);
        days.append(QJsonObject{{u"slot"_s, i}, {u"date"_s, d.toString(Qt::ISODate)},
                                {u"weekday"_s, m_locale.dayName(d.dayOfWeek(), QLocale::ShortFormat)},
                                {u"number"_s, d.day()}, {u"today"_s, d == today}, {u"selected"_s, d == m_selected}, {u"next"_s, d != today && d == agendaDay()},
                                {u"name"_s, dayName(d)}, {u"missing"_s, missing}});
    }

    // timed blocks (one per day an event touches) and all-day bars
    QJsonArray blocks, bars;
    QList<cal::Span> barSpans;
    double earliest = -1;
    for (int column = 0; column < columns.size(); ++column) {
        const QDate day = columns.at(column);
        const qint64 from = cal::dayStart(day, m_zone), to = cal::dayStart(day.addDays(1), m_zone);
        QList<cal::Span> spans;
        QList<QJsonObject> mine;
        for (const QJsonObject &e : events) {
            if (e.value("all_day"_L1).toBool())
                continue;
            const qint64 s = startOf(e), t = endOf(e);
            if (s >= to || (t <= from && !(s == t && s >= from)))
                continue;
            cal::Span span;
            span.from = cal::rowPos(day, std::max(s, from), rows, m_zone);
            span.to = cal::rowPos(day, std::min(t, to), rows, m_zone);
            spans.append(span);
            QJsonObject row = base(e, day);
            const bool before = s < from;
            row.insert(u"seg"_s, keyOf(e) + (before ? u"+"_s + day.toString(u"yyyyMMdd"_s) : QString()));
            row.insert(u"before"_s, before);
            row.insert(u"after"_s, t > to);
            mine.append(row);
            if (!before && (earliest < 0 || span.from < earliest))
                earliest = span.from;
        }
        cal::layoutColumns(spans, 0.5);
        for (int i = 0; i < mine.size(); ++i) {
            QJsonObject row = mine.at(i);
            row.insert(u"column"_s, column);
            row.insert(u"top"_s, spans.at(i).from);
            row.insert(u"length"_s, spans.at(i).to - spans.at(i).from);
            row.insert(u"lane"_s, spans.at(i).column);
            row.insert(u"lanes"_s, spans.at(i).columns);
            blocks.append(row);
        }
    }
    for (const QJsonObject &e : events) {
        if (!e.value("all_day"_L1).toBool())
            continue;
        const int from = std::max<qint64>(0, columns.first().daysTo(firstDayOf(e)));
        const int to = std::min<qint64>(columns.size(), columns.first().daysTo(afterDayOf(e)));
        if (to <= from)
            continue;
        cal::Span span;
        span.from = from;
        span.to = to;
        barSpans.append(span);
        QJsonObject row = base(e, columns.at(from));
        row.insert(u"column"_s, from);
        row.insert(u"span"_s, to - from);
        bars.append(row);
    }
    m_allDayLanes = cal::layoutLanes(barSpans);
    for (int i = 0; i < bars.size(); ++i) {
        QJsonObject row = bars.at(i).toObject();
        row.insert(u"lane"_s, barSpans.at(i).column);
        bars[i] = row;
    }
    // a fresh grid starts at 8, or one hour above the first event when that is earlier
    m_firstRow = std::max(0, std::min<int>(8, earliest < 0 ? 8 : qFloor(earliest) - 1));

    // month cells and the mini month
    const QDate monthStart(m_anchor.year(), m_anchor.month(), 1);
    const QDate gridFirst = weekOf(monthStart);
    QJsonArray month, mini;
    for (int i = 0; i < 42; ++i) {
        const QDate d = gridFirst.addDays(i);
        QJsonObject cell{{u"slot"_s, i}, {u"date"_s, d.toString(Qt::ISODate)}, {u"number"_s, d.day()},
                         {u"inMonth"_s, d.month() == m_anchor.month()}, {u"today"_s, d == today},
                         {u"selected"_s, d == m_selected}, {u"next"_s, d != today && d == agendaDay()}, {u"name"_s, dayName(d)}};
        mini.append(cell);
        QJsonArray list;
        if (m_view == "month"_L1) {
            for (const QJsonObject &e : events) {
                if (firstDayOf(e) > d || afterDayOf(e) <= d)
                    continue;
                QJsonObject row = base(e, d);
                const bool allDay = e.value("all_day"_L1).toBool();
                row.insert(u"allDay"_s, allDay);
                row.insert(u"short"_s, allDay || firstDayOf(e) < d ? QString() : timeText(startOf(e)));
                if (allDay)
                    list.prepend(row);
                else
                    list.append(row);
            }
        }
        cell.insert(u"events"_s, list);
        month.append(cell);
    }

    // the agenda: tomorrow while today is chosen, else the chosen day (the phone lists the chosen day)
    const QDate listed = agendaDay();
    QJsonArray agenda;
    for (const QJsonObject &e : events) {
        if (firstDayOf(e) > listed || afterDayOf(e) <= listed)
            continue;
        QJsonObject row = base(e, listed);
        const QJsonArray people = e.value("attendees"_L1).toArray();
        row.insert(u"email"_s, people.isEmpty() ? QString() : people.first().toObject().value("email"_L1).toString());
        agenda.append(row);
    }

    QJsonArray calendars;
    for (const QJsonValue &v : m_calendars) {
        const QJsonObject c = v.toObject();
        const QString id = c.value("id"_L1).toString();
        calendars.append(QJsonObject{{u"id"_s, id}, {u"name"_s, c.value("name"_L1)},
                                     {u"hue"_s, hueOf(id)}, {u"shown"_s, !m_hidden.contains(id)}});
    }

    m_eventCount = 0;
    for (const QJsonObject &e : events)
        if (firstDayOf(e) < after && afterDayOf(e) > first)
            ++m_eventCount;

    m_days->setRows(days);
    m_blocks->setRows(blocks);
    m_bars->setRows(bars);
    m_month->setRows(month);
    m_mini->setRows(mini);
    m_agenda->setRows(agenda);
    m_calendarsModel->setRows(calendars);
    Q_EMIT changed();
    Q_EMIT nowChanged();
}

int CalendarEngine::nowColumn() const
{
    const QDate today = todayDate();
    for (int i = 0; i < m_days->rowCount(); ++i)
        if (m_days->row(i).value("date"_L1).toString() == today.toString(Qt::ISODate))
            return i;
    return -1;
}

double CalendarEngine::nowRow() const
{
    QList<QDate> columns;
    for (int i = 0; i < m_days->rowCount(); ++i)
        columns.append(QDate::fromString(m_days->row(i).value("date"_L1).toString(), Qt::ISODate));
    return cal::rowPos(todayDate(), nowMs(), cal::rowsFor(columns, m_zone), m_zone);
}

QString CalendarEngine::title() const
{
    if (m_view == "day"_L1)
        return m_locale.toString(m_anchor, u"d MMMM yyyy"_s);
    if (m_view == "week"_L1 && m_days->rowCount() == 7) {
        const QDate a = QDate::fromString(m_days->row(0).value("date"_L1).toString(), Qt::ISODate);
        const QDate b = a.addDays(6);
        if (a.year() != b.year())
            return m_locale.toString(a, u"MMM yyyy"_s) + u" - "_s + m_locale.toString(b, u"MMM yyyy"_s);
        if (a.month() != b.month())
            return m_locale.toString(a, u"MMM"_s) + u" - "_s + m_locale.toString(b, u"MMM yyyy"_s);
    }
    return m_locale.toString(m_anchor, u"MMMM yyyy"_s);
}

QString CalendarEngine::miniTitle() const { return m_locale.toString(m_anchor, u"MMMM yyyy"_s); }

QStringList CalendarEngine::weekdays() const
{
    QStringList out;
    for (int i = 0; i < 7; ++i)
        out << m_locale.dayName((m_locale.firstDayOfWeek() - 1 + i) % 7 + 1, QLocale::NarrowFormat);
    return out;
}

QString CalendarEngine::agendaTitle() const
{
    const QDate today = todayDate(), d = agendaDay();
    if (d == today)
        return tr("Today");
    return d == today.addDays(1) ? tr("Tomorrow (%1)").arg(m_locale.toString(d, u"ddd d"_s))
                                 : m_locale.toString(d, u"dddd d MMMM"_s);
}

} // namespace Taos::Apps
