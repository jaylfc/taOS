// SPDX-License-Identifier: AGPL-3.0-or-later
// The details of the open event and the values of the editor.
#include "calendarengine.h"

#include <QRegularExpression>
#include <QtMath>

#include "caltime.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

QString CalendarEngine::showTime(const QString &hhmm) const
{
    const QTime t = QTime::fromString(hhmm, u"HH:mm"_s);
    if (!t.isValid())
        return hhmm;
    if (!m_locale.timeFormat(QLocale::ShortFormat).contains(u'a', Qt::CaseInsensitive))
        return hhmm;
    const int hour = t.hour() % 12 == 0 ? 12 : t.hour() % 12;
    const QString minutes = t.minute() ? u':' + t.toString(u"mm"_s) : QString();
    return QString::number(hour) + minutes + u' ' + (t.hour() < 12 ? m_locale.amText() : m_locale.pmText());
}

QString CalendarEngine::parseTime(const QString &text) const
{
    static const QRegularExpression re(u"^\\s*(\\d{1,2})(?:[:.]?(\\d{2}))?\\s*([ap])?\\.?m?\\.?\\s*$"_s,
                                       QRegularExpression::CaseInsensitiveOption);
    const auto m = re.match(text);
    if (!m.hasMatch())
        return {};
    int hour = m.captured(1).toInt();
    const int minute = m.captured(2).toInt();
    const QString half = m.captured(3).toLower();
    if (!half.isEmpty()) {
        if (hour < 1 || hour > 12)
            return {};
        hour = hour % 12 + (half == "p"_L1 ? 12 : 0);
    }
    const QTime t(hour, minute);
    return t.isValid() ? t.toString(u"HH:mm"_s) : QString();
}

QString CalendarEngine::dateText(const QString &iso) const
{
    const QDate d = QDate::fromString(iso, Qt::ISODate);
    return d.isValid() ? m_locale.toString(d, u"ddd d MMM yyyy"_s) : iso;
}

QString CalendarEngine::parseDate(const QString &text) const
{
    const QString t = text.trimmed();
    for (QDate d : {QDate::fromString(t, Qt::ISODate), m_locale.toDate(t, u"ddd d MMM yyyy"_s),
                    m_locale.toDate(t, u"d MMM yyyy"_s), m_locale.toDate(t, u"d MMMM yyyy"_s)})
        if (d.isValid())
            return d.toString(Qt::ISODate);
    return {};
}

QVariantList CalendarEngine::monthDays(const QString &iso) const
{
    QDate d = QDate::fromString(iso, Qt::ISODate);
    if (!d.isValid())
        d = todayDate();
    const QDate month(d.year(), d.month(), 1);
    const QDate first = month.addDays(-((month.dayOfWeek() - m_locale.firstDayOfWeek() + 7) % 7));
    QVariantList out;
    for (int i = 0; i < 42; ++i) {
        const QDate day = first.addDays(i);
        out << QVariantMap{{u"date"_s, day.toString(Qt::ISODate)}, {u"number"_s, day.day()},
                           {u"inMonth"_s, day.month() == d.month()}, {u"today"_s, day == todayDate()},
                           {u"selected"_s, day == d}, {u"name"_s, m_locale.toString(day, u"dddd d MMMM"_s)}};
    }
    return out;
}

QVariantMap CalendarEngine::blank(const QString &date, double row) const
{
    QDate day = QDate::fromString(date, Qt::ISODate);
    if (!day.isValid())
        day = m_selected;
    int minutes = 9 * 60;
    if (row >= 0) {
        QList<QDate> columns;
        for (int i = 0; i < m_days->rowCount(); ++i)
            columns.append(QDate::fromString(m_days->row(i).value("date"_L1).toString(), Qt::ISODate));
        const QTime t = QDateTime::fromMSecsSinceEpoch(
            cal::instantAt(day, qFloor(row * 2) / 2.0, cal::rowsFor(columns, m_zone), m_zone), m_zone).time();
        minutes = t.hour() * 60 + t.minute();
    } else if (day == todayDate()) {
        const QTime now = QDateTime::fromMSecsSinceEpoch(nowMs(), m_zone).time();
        minutes = std::min(23, now.hour() + 1) * 60;
    }
    const QTime start(minutes / 60, minutes % 60);
    const int endMinutes = minutes + 60;
    const QTime end((endMinutes / 60) % 24, endMinutes % 60);
    QString calendar;
    for (const QJsonValue &v : m_calendars) {
        const QJsonObject c = v.toObject();
        if (calendar.isEmpty() || c.value("is_default"_L1).toBool())
            calendar = c.value("id"_L1).toString();
    }
    return {{u"key"_s, QString()}, {u"title"_s, QString()}, {u"allDay"_s, false},
            {u"date"_s, day.toString(Qt::ISODate)},
            {u"endDate"_s, day.addDays(endMinutes >= 24 * 60 ? 1 : 0).toString(Qt::ISODate)},
            {u"start"_s, start.toString(u"HH:mm"_s)}, {u"end"_s, end.toString(u"HH:mm"_s)},
            {u"place"_s, QString()}, {u"notes"_s, QString()}, {u"people"_s, QString()},
            {u"calendarId"_s, calendar}, {u"repeat"_s, QString()}, {u"version"_s, 0}};
}

QVariantMap CalendarEngine::formFor(const QJsonObject &e) const
{
    const bool allDay = e.value("all_day"_L1).toBool();
    const QDateTime s = QDateTime::fromMSecsSinceEpoch(startOf(e), m_zone);
    const QDateTime t = QDateTime::fromMSecsSinceEpoch(endOf(e), m_zone);
    QStringList people;
    for (const QJsonValue &v : e.value("attendees"_L1).toArray()) {
        const QJsonObject p = v.toObject();
        const QString name = p.value("name"_L1).toString(), email = p.value("email"_L1).toString();
        people << (email.isEmpty() ? name : name.isEmpty() ? email : name + u" <"_s + email + u'>');
    }
    const QString rule = e.value("rrule"_L1).toString();
    return {{u"key"_s, keyOf(e)}, {u"title"_s, e.value("title"_L1).toString()}, {u"allDay"_s, allDay},
            // an all-day event's stored end is the day after; the form shows its last day
            {u"date"_s, firstDayOf(e).toString(Qt::ISODate)},
            {u"endDate"_s, (allDay ? afterDayOf(e).addDays(-1) : t.date()).toString(Qt::ISODate)},
            {u"start"_s, allDay ? u"09:00"_s : s.toString(u"HH:mm"_s)},
            {u"end"_s, allDay ? u"10:00"_s : t.toString(u"HH:mm"_s)},
            {u"place"_s, e.value("location"_L1).toString()}, {u"notes"_s, e.value("notes"_L1).toString()},
            {u"people"_s, people.join(u", "_s)}, {u"calendarId"_s, e.value("calendar_id"_L1).toString()},
            {u"repeat"_s, rule}, {u"version"_s, e.value("version"_L1).toInt()}};
}

QVariantMap CalendarEngine::form(const QString &key) const
{
    const QJsonObject e = eventFor(key);
    return e.isEmpty() ? QVariantMap() : formFor(e);
}

void CalendarEngine::open(const QString &key)
{
    m_openKey = key;
    updateDetail();
}

void CalendarEngine::updateDetail()
{
    QVariantMap detail;
    const QJsonObject e = m_openKey.isEmpty() ? QJsonObject() : eventFor(m_openKey);
    if (!e.isEmpty()) {
        const bool allDay = e.value("all_day"_L1).toBool();
        const QDate first = firstDayOf(e), last = afterDayOf(e).addDays(-1);
        const auto date = [this](const QDate &d) { return m_locale.toString(d, u"ddd d MMM"_s); };
        QString when = date(first);
        if (allDay)
            when += (last > first ? u" - "_s + date(last) : QString()) + u" · "_s + tr("All day");
        else if (last > first)
            when += u" "_s + timeText(startOf(e)) + u" - "_s + date(last) + u" "_s + timeText(endOf(e));
        else
            when += u" · "_s + rangeText(e);
        // the event keeps its own zone: say what it reads there when that differs from here
        QString zoneText;
        const QByteArray own = e.value("tzid"_L1).toString().toLatin1();
        if (!allDay && QTimeZone::isTimeZoneIdAvailable(own)) {
            const QTimeZone z(own);
            const QDateTime s = QDateTime::fromMSecsSinceEpoch(startOf(e), z);
            const QDateTime t = QDateTime::fromMSecsSinceEpoch(endOf(e), z);
            if (s.offsetFromUtc() != QDateTime::fromMSecsSinceEpoch(startOf(e), m_zone).offsetFromUtc())
                zoneText = tr("%1 - %2 in %3").arg(showTime(s.time().toString(u"HH:mm"_s)),
                                                   showTime(t.time().toString(u"HH:mm"_s)),
                                                   QString::fromLatin1(own).section(u'/', -1).replace(u'_', u' '));
        }
        detail = formFor(e);
        const QJsonObject calendar = calendarRow(e.value("calendar_id"_L1).toString());
        detail.insert(u"when"_s, when);
        detail.insert(u"zone"_s, zoneText);
        detail.insert(u"attendees"_s, e.value("attendees"_L1).toArray().toVariantList());
        detail.insert(u"calendarName"_s, calendar.value("name"_L1).toString());
        detail.insert(u"hue"_s, hueOf(e.value("calendar_id"_L1).toString()));
        detail.insert(u"repeats"_s, !e.value("rrule"_L1).toString().isEmpty()
                                        || !e.value("parent_id"_L1).toString().isEmpty());
        detail.insert(u"moveLabel"_s, tr("Move to Next Week (%1)").arg(m_locale.toString(first.addDays(7), u"ddd d"_s)));
    } else if (m_loaded) {
        m_openKey.clear();
    }
    if (detail != m_detail) {
        m_detail = detail;
        Q_EMIT detailChanged();
    }
}

} // namespace Taos::Apps
