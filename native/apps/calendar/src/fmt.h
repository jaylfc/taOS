// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Calendar formatting helpers.

#include <QDateTime>
#include <QString>
#include <QLocale>

namespace Taos::Calendar {

inline QString formatTime(const QDateTime &dt, bool use24h = true) {
    if (!dt.isValid()) return {};
    if (use24h) return dt.toString(QStringLiteral("HH:mm"));
    return dt.toString(QStringLiteral("h:mm ap"));
}

inline QString formatDate(const QDateTime &dt) {
    if (!dt.isValid()) return {};
    return QLocale().toString(dt.date(), QLocale::LongFormat);
}

inline QString formatDateShort(const QDateTime &dt) {
    if (!dt.isValid()) return {};
    return QLocale().toString(dt.date(), QLocale::ShortFormat);
}

inline QString formatMonthYear(const QDateTime &dt) {
    if (!dt.isValid()) return {};
    return dt.toString(QStringLiteral("MMMM yyyy"));
}

inline QString formatWeekday(const QDateTime &dt) {
    if (!dt.isValid()) return {};
    return dt.toString(QStringLiteral("ddd"));
}

inline QString formatDayOfMonth(const QDateTime &dt) {
    if (!dt.isValid()) return {};
    return dt.toString(QStringLiteral("d"));
}

inline QString formatEventTimeRange(const QDateTime &start, const QDateTime &end, bool allDay) {
    if (allDay) return QObject::tr("All day");
    if (!start.isValid() || !end.isValid()) return {};
    if (start.date() == end.date()) {
        return QStringLiteral("%1 – %2").arg(formatTime(start), formatTime(end));
    }
    return QStringLiteral("%1 – %2").arg(formatDateTime(start), formatDateTime(end));
}

inline QString formatDateTime(const QDateTime &dt) {
    if (!dt.isValid()) return {};
    return QStringLiteral("%1 %2").arg(formatDate(dt), formatTime(dt));
}

inline QString formatRelativeDate(const QDateTime &dt) {
    if (!dt.isValid()) return {};
    const QDate today = QDate::currentDate();
    const QDate d = dt.date();
    const int diff = today.daysTo(d);
    if (diff == 0) return QObject::tr("Today");
    if (diff == 1) return QObject::tr("Tomorrow");
    if (diff == -1) return QObject::tr("Yesterday");
    if (diff > 1 && diff < 7) return dt.toString(QStringLiteral("dddd"));
    return formatDateShort(dt);
}

inline QDateTime startOfDay(const QDateTime &dt) {
    return QDateTime(dt.date(), QTime(0, 0), dt.timeZone());
}

inline QDateTime endOfDay(const QDateTime &dt) {
    return QDateTime(dt.date(), QTime(23, 59, 59), dt.timeZone());
}

inline QDateTime startOfWeek(const QDateTime &dt, int firstDayOfWeek = 1) { // 1 = Monday
    QDate d = dt.date();
    int dow = d.dayOfWeek(); // 1=Mon ... 7=Sun
    int diff = (dow - firstDayOfWeek + 7) % 7;
    return QDateTime(d.addDays(-diff), QTime(0, 0), dt.timeZone());
}

inline QDateTime endOfWeek(const QDateTime &dt, int firstDayOfWeek = 1) {
    return startOfWeek(dt, firstDayOfWeek).addDays(6).addSecs(86399);
}

inline QDateTime addWeeks(const QDateTime &dt, int weeks) {
    return dt.addDays(weeks * 7);
}

inline QDateTime snapToQuarterHour(const QDateTime &dt) {
    // Snap to nearest 15-minute boundary
    int mins = dt.time().minute();
    int snapped = ((mins + 7) / 15) * 15; // round to nearest 15
    if (snapped >= 60) {
        return dt.addSecs((60 - mins) * 60);
    }
    return dt.addSecs((snapped - mins) * 60);
}

} // namespace Taos::Calendar
