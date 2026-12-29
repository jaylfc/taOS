// SPDX-License-Identifier: AGPL-3.0-or-later
#include "caltime.h"

#include <QtMath>
#include <algorithm>

namespace Taos::Apps::cal {

namespace {
constexpr qint64 kHour = 3600 * 1000;

QDateTime at(qint64 ms, const QTimeZone &z) { return QDateTime::fromMSecsSinceEpoch(ms, z); }
/// The wall clock of an instant as if it were UTC: plain arithmetic, no clock changes.
QDateTime naive(qint64 ms, const QTimeZone &z)
{
    const QDateTime t = at(ms, z);
    return QDateTime(t.date(), t.time(), QTimeZone::UTC);
}
}

qint64 dayStart(const QDate &d, const QTimeZone &z) { return d.startOfDay(z).toMSecsSinceEpoch(); }

QList<QPair<HourRow, qint64>> hoursOf(const QDate &d, const QTimeZone &z)
{
    QList<QPair<HourRow, qint64>> out;
    const qint64 end = dayStart(d.addDays(1), z);
    int last = -1;
    for (qint64 ms = dayStart(d, z); ms < end; ms += kHour) {
        const int hour = at(ms, z).time().hour();
        out.append({HourRow{hour, hour == last ? 1 : 0}, ms});
        last = hour;
    }
    return out;
}

QList<HourRow> rowsFor(const QList<QDate> &days, const QTimeZone &z)
{
    QList<HourRow> rows;
    for (const QDate &d : days)
        for (const auto &h : hoursOf(d, z))
            if (!rows.contains(h.first))
                rows.append(h.first);
    std::sort(rows.begin(), rows.end());
    return rows;
}

double rowPos(const QDate &day, qint64 ms, const QList<HourRow> &rows, const QTimeZone &z)
{
    const auto hours = hoursOf(day, z);
    if (hours.isEmpty() || ms <= hours.first().second)
        return 0;
    if (ms >= dayStart(day.addDays(1), z))
        return rows.size();
    for (int i = hours.size() - 1; i >= 0; --i) {
        if (ms >= hours.at(i).second) {
            const int row = rows.indexOf(hours.at(i).first);
            return row + std::min(1.0, double(ms - hours.at(i).second) / kHour);
        }
    }
    return 0;
}

bool hasRow(const QDate &day, const HourRow &row, const QTimeZone &z)
{
    for (const auto &h : hoursOf(day, z))
        if (h.first == row)
            return true;
    return false;
}

qint64 instantAt(const QDate &day, double pos, const QList<HourRow> &rows, const QTimeZone &z)
{
    const auto hours = hoursOf(day, z);
    const int row = qFloor(pos);
    const double part = pos - row;
    if (row >= rows.size())
        return dayStart(day.addDays(1), z);
    const HourRow wanted = rows.at(std::max(0, row));
    for (const auto &h : hours)
        if (h.first == wanted)
            return h.second + (row < 0 ? 0 : qRound64(part * kHour));
    for (const auto &h : hours)
        if (wanted < h.first)
            return h.second;
    return dayStart(day.addDays(1), z);
}

QString isoLocal(qint64 ms, const QTimeZone &z)
{
    const QDateTime t = at(ms, z);
    const int off = t.offsetFromUtc();
    const int a = qAbs(off);
    return t.date().toString(Qt::ISODate) + u'T' + t.time().toString(QStringLiteral("HH:mm:ss"))
         + QStringLiteral("%1%2:%3").arg(off < 0 ? u'-' : u'+').arg(a / 3600, 2, 10, QLatin1Char('0'))
               .arg((a % 3600) / 60, 2, 10, QLatin1Char('0'));
}

qint64 parseIso(const QString &s)
{
    const QDateTime t = QDateTime::fromString(s, Qt::ISODateWithMs);
    return t.isValid() ? t.toMSecsSinceEpoch() : 0;
}

qint64 addWall(qint64 ms, qint64 seconds, const QTimeZone &z)
{
    const QDateTime w = naive(ms, z).addSecs(seconds);
    return QDateTime(w.date(), w.time(), z).toMSecsSinceEpoch();
}

qint64 wallDelta(qint64 a, qint64 b, const QTimeZone &z) { return naive(a, z).secsTo(naive(b, z)); }

} // namespace Taos::Apps::cal
