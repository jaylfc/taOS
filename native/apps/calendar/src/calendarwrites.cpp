// SPDX-License-Identifier: AGPL-3.0-or-later
// Every change the person makes: move, resize, next week, delete, new date and time, the editor, create.
#include "calendarengine.h"

#include <QRegularExpression>
#include <QtMath>
#include <algorithm>

#include "caltime.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
/// "Sam Chen <sam@x>, pat@x" -> attendees; a person already on the event keeps their answer.
QJsonArray attendees(const QString &text, const QJsonArray &before)
{
    static const QRegularExpression angled(u"^(.*)<([^>]*)>$"_s);
    QJsonArray out;
    for (const QString &part : text.split(u',', Qt::SkipEmptyParts)) {
        QString name = part.trimmed(), email;
        const auto m = angled.match(name);
        if (m.hasMatch()) {
            name = m.captured(1).trimmed();
            email = m.captured(2).trimmed();
        } else if (name.contains(u'@')) {
            email = name;
            name.clear();
        }
        if (name.isEmpty() && email.isEmpty())
            continue;
        QString status = u"pending"_s;
        for (const QJsonValue &v : before) {
            const QJsonObject p = v.toObject();
            if (p.value("email"_L1).toString() == email && (!email.isEmpty() || p.value("name"_L1).toString() == name))
                status = p.value("status"_L1).toString(status);
        }
        out.append(QJsonObject{{u"name"_s, name}, {u"email"_s, email}, {u"status"_s, status}});
    }
    return out;
}
}

void CalendarEngine::setSaving(bool on)
{
    if (m_saving == on)
        return;
    m_saving = on;
    Q_EMIT savingChanged();
    if (!on && m_undoWanted) {
        m_undoWanted = false;
        QMetaObject::invokeMethod(this, &CalendarEngine::undo, Qt::QueuedConnection);
    }
}

void CalendarEngine::moveBy(const QString &key, int days, double rows)
{
    const QJsonObject e = eventFor(key);
    if (e.isEmpty() || (days == 0 && qFuzzyIsNull(rows)))
        return;
    Change c{u"move"_s, e, {}, 0, 0, {}, {}, e.value("version"_L1).toInt(), key, false};
    if (e.value("all_day"_L1).toBool()) {
        if (days == 0)
            return;
        c.startDate = firstDayOf(e).addDays(days).toString(Qt::ISODate);
        c.endDate = afterDayOf(e).addDays(days).toString(Qt::ISODate);
    } else {
        QList<QDate> columns;
        for (int i = 0; i < m_days->rowCount(); ++i)
            columns.append(QDate::fromString(m_days->row(i).value("date"_L1).toString(), Qt::ISODate));
        const qint64 start = startOf(e);
        const QDate day = QDateTime::fromMSecsSinceEpoch(start, m_zone).date();
        const QList<cal::HourRow> grid = cal::rowsFor(columns.contains(day) ? columns : QList<QDate>{day}, m_zone);
        if (qFuzzyIsNull(rows)) { // another day, the same time on the clock
            c.start = cal::addWall(start, qint64(days) * 86400, m_zone);
        } else {
            const double pos = qRound((cal::rowPos(day, start, grid, m_zone) + rows) * 4) / 4.0;
            c.start = cal::instantAt(day.addDays(days), std::clamp(pos, 0.0, grid.size() - 0.25), grid, m_zone);
        }
        c.end = c.start + (endOf(e) - start);
        if (c.start == start)
            return;
    }
    submit(c);
}

void CalendarEngine::resizeBy(const QString &key, double rows)
{
    const QJsonObject e = eventFor(key);
    if (e.isEmpty() || qFuzzyIsNull(rows) || e.value("all_day"_L1).toBool())
        return;
    const qint64 start = startOf(e), end = endOf(e);
    const QDate day = QDateTime::fromMSecsSinceEpoch(std::max(start, end - 1), m_zone).date();
    const QList<cal::HourRow> grid = cal::rowsFor({day}, m_zone);
    const double pos = qRound((cal::rowPos(day, end, grid, m_zone) + rows) * 4) / 4.0;
    Change c{u"move"_s, e, {}, start, 0, {}, {}, e.value("version"_L1).toInt(), key, false};
    c.end = cal::instantAt(day, std::clamp(pos, 0.0, double(grid.size())), grid, m_zone);
    c.end = std::max(c.end, start + 15 * 60 * 1000);
    if (c.end != end)
        submit(c);
}

void CalendarEngine::nextWeek(const QString &key)
{
    const QJsonObject e = eventFor(key);
    if (!e.isEmpty())
        submit({u"next"_s, e, {}, 0, 0, {}, {}, e.value("version"_L1).toInt(), key, false});
}

void CalendarEngine::remove(const QString &key)
{
    const QJsonObject e = eventFor(key);
    if (!e.isEmpty())
        submit({u"delete"_s, e, {}, 0, 0, {}, {}, e.value("version"_L1).toInt(), key, false});
}

/// The times of a form into a change; a problem in words, or "".
QString CalendarEngine::times(const QVariantMap &f, Change *c) const
{
    const QDate day = QDate::fromString(f.value(u"date"_s).toString(), Qt::ISODate);
    QDate last = QDate::fromString(f.value(u"endDate"_s).toString(), Qt::ISODate);
    if (!day.isValid())
        return tr("Enter a date, for example %1.").arg(dateText(today()));
    if (!last.isValid())
        last = day;
    if (f.value(u"allDay"_s).toBool()) {
        if (last < day)
            return tr("The last day is before the first.");
        c->startDate = day.toString(Qt::ISODate);
        c->endDate = last.addDays(1).toString(Qt::ISODate);
        return {};
    }
    const QTime a = QTime::fromString(f.value(u"start"_s).toString(), u"HH:mm"_s);
    const QTime b = QTime::fromString(f.value(u"end"_s).toString(), u"HH:mm"_s);
    if (!a.isValid() || !b.isValid())
        return tr("Enter times like 09:30.");
    c->start = QDateTime(day, a, m_zone).toMSecsSinceEpoch();
    c->end = QDateTime(last, b, m_zone).toMSecsSinceEpoch();
    if (c->end < c->start)
        return tr("The end is before the start.");
    return {};
}

QString CalendarEngine::reschedule(const QString &key, const QVariantMap &when)
{
    const QJsonObject e = eventFor(key);
    if (e.isEmpty())
        return tr("This event is no longer there.");
    const QVariantMap before = formFor(e);
    QVariantMap now = before;
    now.insert(when);
    // a new start date takes the end with it
    const QDate a = QDate::fromString(before.value(u"date"_s).toString(), Qt::ISODate);
    const QDate b = QDate::fromString(now.value(u"date"_s).toString(), Qt::ISODate);
    if (b.isValid() && a != b) {
        const QDate end = QDate::fromString(before.value(u"endDate"_s).toString(), Qt::ISODate);
        now.insert(u"endDate"_s, end.addDays(a.daysTo(b)).toString(Qt::ISODate));
    }
    Change c{u"move"_s, e, {}, 0, 0, {}, {}, when.value(u"version"_s, e.value("version"_L1).toInt()).toInt(), key, false};
    const QString problem = times(now, &c);
    if (problem.isEmpty() && (now != before))
        submit(c);
    return problem;
}

QString CalendarEngine::save(const QVariantMap &f, const QVariantMap &original)
{
    const QString key = f.value(u"key"_s).toString();
    const QString title = f.value(u"title"_s).toString().trimmed();
    if (title.isEmpty())
        return tr("Give the event a title.");
    const auto differs = [&](const char *name) {
        return f.value(QLatin1String(name)) != original.value(QLatin1String(name));
    };
    const bool retimed = key.isEmpty() || differs("allDay") || differs("date") || differs("endDate")
                      || (!f.value(u"allDay"_s).toBool() && (differs("start") || differs("end")));
    Change c;
    c.kind = u"patch"_s;
    c.key = key;
    c.fromForm = true;
    c.version = f.value(u"version"_s).toInt();
    if (retimed) {
        const QString problem = times(f, &c);
        if (!problem.isEmpty())
            return problem;
    }
    const QJsonObject e = key.isEmpty() ? QJsonObject() : eventFor(key);
    if (!key.isEmpty() && e.isEmpty())
        return tr("This event is no longer there. Your text is still here.");
    c.event = e;
    const bool allDay = f.value(u"allDay"_s).toBool();
    if (key.isEmpty()) {
        QJsonObject body{{u"title"_s, title}, {u"all_day"_s, allDay},
                         {u"location"_s, f.value(u"place"_s).toString().trimmed()},
                         {u"notes"_s, f.value(u"notes"_s).toString()},
                         {u"attendees"_s, attendees(f.value(u"people"_s).toString(), {})}};
        if (allDay) {
            body.insert(u"start"_s, c.startDate);
            body.insert(u"end"_s, c.endDate);
        } else {
            body.insert(u"start"_s, cal::isoLocal(c.start, m_zone));
            body.insert(u"end"_s, cal::isoLocal(c.end, m_zone));
            body.insert(u"tzid"_s, QString::fromLatin1(m_zone.id()));
        }
        if (!f.value(u"repeat"_s).toString().isEmpty())
            body.insert(u"rrule"_s, f.value(u"repeat"_s).toString());
        create(f, body);
        return {};
    }
    if (differs("title"))
        c.fields.insert(u"title"_s, title);
    if (differs("place"))
        c.fields.insert(u"location"_s, f.value(u"place"_s).toString().trimmed());
    if (differs("notes"))
        c.fields.insert(u"notes"_s, f.value(u"notes"_s).toString());
    if (differs("people"))
        c.fields.insert(u"attendees"_s, attendees(f.value(u"people"_s).toString(),
                                                  e.value("attendees"_L1).toArray()));
    if (differs("calendarId"))
        c.fields.insert(u"calendar_id"_s, f.value(u"calendarId"_s).toString());
    if (differs("repeat"))
        c.fields.insert(u"rrule"_s, f.value(u"repeat"_s).toString());
    if (retimed)
        c.fields.insert(u"all_day"_s, allDay);
    if (c.fields.isEmpty()) {
        Q_EMIT saved(key);
        return {};
    }
    submit(c);
    return {};
}

void CalendarEngine::create(const QVariantMap &f, const QJsonObject &body)
{
    if (!m_client || m_saving)
        return;
    setSaving(true);
    const auto post = [this](QJsonObject b) {
        on(Taos::Calendar(m_client).createEvent(b), [this](const Taos::Result &r) {
            setSaving(false);
            if (!r.ok()) {
                Q_EMIT saveFailed(r.error.userMessage());
                return;
            }
            const QJsonObject e = r.value.toObject();
            const QString title = e.value("title"_L1).toString();
            m_undo.append({u"delete"_s, e.value("id"_L1).toString(), {},
                           QJsonObject{{u"version"_s, e.value("version"_L1)}}, title});
            note(tr("Added \"%1\".").arg(title), u"neutral"_s, true);
            Q_EMIT saved(keyOf(e));
            refresh();
        });
    };
    const QString calendar = f.value(u"calendarId"_s).toString();
    QJsonObject b = body;
    if (!calendar.isEmpty()) {
        b.insert(u"calendar_id"_s, calendar);
        post(b);
        return;
    }
    // a new account has no calendar yet: make the first one, then the event
    on(Taos::Calendar(m_client).createCalendar({{u"name"_s, tr("Calendar")}, {u"is_default"_s, true}}),
       [this, post, b](const Taos::Result &r) mutable {
           if (!r.ok()) {
               setSaving(false);
               Q_EMIT saveFailed(r.error.userMessage());
               return;
           }
           b.insert(u"calendar_id"_s, r.value.toObject().value("id"_L1));
           post(b);
       });
}

} // namespace Taos::Apps
