// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Calendar time: local days with 23, 24 or 25 hours, the hour rows of a time grid, and the ISO text
// the controller takes. No Qt object, no network.
#include <QDate>
#include <QDateTime>
#include <QList>
#include <QString>
#include <QTimeZone>

namespace Taos::Apps::cal {

/// One hour row of the grid: a wall clock hour; `fold` 1 is its second time round (clocks go back).
struct HourRow {
    int hour = 0;
    int fold = 0;
    bool operator==(const HourRow &o) const { return hour == o.hour && fold == o.fold; }
    bool operator<(const HourRow &o) const { return hour != o.hour ? hour < o.hour : fold < o.fold; }
};

qint64 dayStart(const QDate &d, const QTimeZone &z);
/// The hours that exist on a day, each with the instant it begins (ms).
QList<QPair<HourRow, qint64>> hoursOf(const QDate &d, const QTimeZone &z);
/// The rows a grid showing these days needs (all hours that exist on any of them).
QList<HourRow> rowsFor(const QList<QDate> &days, const QTimeZone &z);
/// Where an instant stands on the rows of its day; clamped to 0 .. rows.size().
double rowPos(const QDate &day, qint64 ms, const QList<HourRow> &rows, const QTimeZone &z);
/// The instant at a row position of a day; an hour that does not exist that day gives the next one that does.
qint64 instantAt(const QDate &day, double pos, const QList<HourRow> &rows, const QTimeZone &z);
/// Is this row an hour of this day?
bool hasRow(const QDate &day, const HourRow &row, const QTimeZone &z);

/// "2026-12-29T09:00:00+01:00": always with an offset, never "Z".
QString isoLocal(qint64 ms, const QTimeZone &z);
/// An ISO time with offset, or 0 when it is not one.
qint64 parseIso(const QString &s);
/// The same wall clock time `days` days later (or earlier), in zone z.
qint64 addWall(qint64 ms, qint64 seconds, const QTimeZone &z);
/// Wall clock seconds from a to b in zone z (a clock change between them does not count).
qint64 wallDelta(qint64 a, qint64 b, const QTimeZone &z);

} // namespace Taos::Apps::cal
