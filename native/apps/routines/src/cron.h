// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Five field cron as the controller reads it (croniter: UTC, day of month OR day
// of week when both are restricted), and the same schedule in words for a person
// whose clock is `offsetMin` minutes ahead of UTC.
#include <QList>
#include <QString>
#include <bitset>
#include <optional>

namespace Taos::Apps::Cron {

struct Schedule {
    std::bitset<60> minutes;
    std::bitset<24> hours;
    std::bitset<32> days;      // 1..31
    std::bitset<13> months;    // 1..12
    std::bitset<7> weekdays;   // 0 is Sunday
    bool anyDay = true, anyWeekday = true;
    QString fields[5];
};

/// Empty for text that is not five valid fields.
std::optional<Schedule> parse(const QString &text);
/// The first minute after `after` (Unix seconds) that matches; 0 if none does.
qint64 next(const Schedule &s, qint64 after);
/// "Every weekday at 09:00". "" for text that cannot be read; "Custom schedule" for one with no plain words.
QString words(const QString &text, int offsetMin);

enum class Every { Minutes, Hour, Day, Weekdays, Week, Month, Other };
/// What the picker shows, in the person's own time.
struct Choice {
    Every every = Every::Day;
    int step = 15;             // Minutes
    int hour = 9, minute = 0;
    int weekday = 1;           // 0 is Sunday
    int day = 1;               // of the month
};
/// The cron text (UTC) for a choice; "" when UTC cannot express it (a monthly day that falls in another month).
QString build(const Choice &c, int offsetMin);
/// The choice that builds `text`, or Every::Other.
Choice choiceOf(const QString &text, int offsetMin);

} // namespace Taos::Apps::Cron
