// SPDX-License-Identifier: AGPL-3.0-or-later
#include "cron.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QStringList>
#include <QTimeZone>

using namespace Qt::StringLiterals;

namespace Taos::Apps::Cron {

namespace {

QString tr(const char *s) { return QCoreApplication::translate("Cron", s); }

/// One field: lists of values, ranges and steps, with names where the field has them.
template <size_t N>
bool field(const QString &text, int min, int max, const QStringList &names, std::bitset<N> &out)
{
    const auto value = [&](const QString &t) {
        bool ok = false;
        const int v = t.toInt(&ok);
        if (ok)
            return v;
        const int i = names.indexOf(t.toLower());
        return i < 0 ? -1 : i + min;
    };
    const QStringList parts = text.split(u',');
    for (const QString &part : parts) {
        const QStringList stepped = part.split(u'/');
        int step = 1;
        if (stepped.size() > 2)
            return false;
        if (stepped.size() == 2) {
            bool ok = false;
            step = stepped.at(1).toInt(&ok);
            if (!ok || step < 1)
                return false;
        }
        int from = min, to = max;
        if (stepped.at(0) != u"*"_s) {
            const QStringList range = stepped.at(0).split(u'-');
            if (range.size() > 2)
                return false;
            from = value(range.at(0));
            to = range.size() == 2 ? value(range.at(1)) : stepped.size() == 2 ? max : from;
        }
        if (from < min || to > max || from > to)
            return false;
        for (int v = from; v <= to; v += step)
            out.set(size_t(v));
    }
    return true;
}

QString dayName(int d)
{
    static const char *names[] = {QT_TRANSLATE_NOOP("Cron", "Sunday"), QT_TRANSLATE_NOOP("Cron", "Monday"),
                                  QT_TRANSLATE_NOOP("Cron", "Tuesday"), QT_TRANSLATE_NOOP("Cron", "Wednesday"),
                                  QT_TRANSLATE_NOOP("Cron", "Thursday"), QT_TRANSLATE_NOOP("Cron", "Friday"),
                                  QT_TRANSLATE_NOOP("Cron", "Saturday")};
    return tr(names[d]);
}

QString ordinal(int n)
{
    const QString suffix = n % 100 >= 11 && n % 100 <= 13 ? u"th"_s
                           : n % 10 == 1 ? u"st"_s : n % 10 == 2 ? u"nd"_s : n % 10 == 3 ? u"rd"_s : u"th"_s;
    return QString::number(n) + suffix;
}

QString clock(int minuteOfDay)
{
    return u"%1:%2"_s.arg(minuteOfDay / 60, 2, 10, u'0').arg(minuteOfDay % 60, 2, 10, u'0');
}

/// The one value of a field written as a plain number, or -1.
int plain(const QString &f)
{
    bool ok = false;
    const int v = f.toInt(&ok);
    return ok ? v : -1;
}

/// The step of "*/n", or 0.
int everyNth(const QString &f)
{
    if (!f.startsWith(u"*/"_s))
        return 0;
    bool ok = false;
    const int v = f.mid(2).toInt(&ok);
    return ok ? v : 0;
}

/// Minute of the day moved by `offset`, and how many days that moved.
int moved(int minuteOfDay, int offset, int *days)
{
    int t = minuteOfDay + offset;
    *days = t < 0 ? -1 : t >= 1440 ? 1 : 0;
    return (t + 1440) % 1440;
}

std::bitset<7> turned(const std::bitset<7> &in, int days)
{
    std::bitset<7> out;
    for (int d = 0; d < 7; ++d)
        if (in.test(d))
            out.set((d + days + 7) % 7);
    return out;
}

QString weekWords(const std::bitset<7> &set, const QString &at)
{
    if (set.count() == 7)
        return tr("Every day at %1").arg(at);
    if (set.to_ulong() == 0b0111110)
        return tr("Every weekday at %1").arg(at);
    if (set.to_ulong() == 0b1000001)
        return tr("Saturdays and Sundays at %1").arg(at);
    QStringList names;
    for (int i = 1; i <= 7; ++i) // the week starts on Monday
        if (set.test(i % 7))
            names << dayName(i % 7);
    const QString last = names.takeLast();
    const QString list = names.isEmpty() ? last : tr("%1 and %2").arg(names.join(u", "_s), last);
    return tr("Every %1 at %2").arg(list, at);
}

QString cronText(const QString &m, const QString &h, const QString &d, const QString &w)
{
    return u"%1 %2 %3 * %4"_s.arg(m, h, d, w);
}

QString weekField(const std::bitset<7> &set)
{
    if (set.to_ulong() == 0b0111110)
        return u"1-5"_s;
    QStringList out;
    int from = -1;
    for (int d = 0; d <= 7; ++d) {
        const bool on = d < 7 && set.test(d);
        if (on && from < 0)
            from = d;
        if (!on && from >= 0) {
            if (d - from >= 3)
                out << u"%1-%2"_s.arg(from).arg(d - 1);
            else
                for (int v = from; v < d; ++v)
                    out << QString::number(v);
            from = -1;
        }
    }
    return out.join(u',');
}

} // namespace

std::optional<Schedule> parse(const QString &text)
{
    const QStringList f = text.simplified().split(u' ', Qt::SkipEmptyParts);
    if (f.size() != 5)
        return std::nullopt;
    static const QStringList months = u"jan feb mar apr may jun jul aug sep oct nov dec"_s.split(u' ');
    static const QStringList days = u"sun mon tue wed thu fri sat"_s.split(u' ');
    Schedule s;
    std::bitset<8> week;
    if (!field(f[0], 0, 59, {}, s.minutes) || !field(f[1], 0, 23, {}, s.hours) || !field(f[2], 1, 31, {}, s.days)
        || !field(f[3], 1, 12, months, s.months) || !field(f[4], 0, 7, days, week))
        return std::nullopt;
    for (int d = 0; d < 8; ++d)
        if (week.test(d))
            s.weekdays.set(d % 7); // 7 is Sunday too
    s.anyDay = f[2] == u"*"_s;
    s.anyWeekday = f[4] == u"*"_s;
    for (int i = 0; i < 5; ++i)
        s.fields[i] = f[i];
    return s;
}

qint64 next(const Schedule &s, qint64 after)
{
    const qint64 from = (after / 60 + 1) * 60;
    QDate date = QDateTime::fromSecsSinceEpoch(from, QTimeZone::UTC).date();
    for (int i = 0; i < 366 * 9; ++i, date = date.addDays(1)) { // 29 February can be eight years off
        if (!s.months.test(date.month()))
            continue;
        const bool day = s.days.test(date.day()), week = s.weekdays.test(date.dayOfWeek() % 7);
        if (!(s.anyDay || s.anyWeekday ? day && week : day || week))
            continue;
        const qint64 midnight = QDateTime(date, QTime(0, 0), QTimeZone::UTC).toSecsSinceEpoch();
        for (int h = 0; h < 24; ++h) {
            if (!s.hours.test(h) || midnight + h * 3600 + 3599 < from)
                continue;
            for (int m = 0; m < 60; ++m)
                if (s.minutes.test(m) && midnight + h * 3600 + m * 60 >= from)
                    return midnight + h * 3600 + m * 60;
        }
    }
    return 0;
}

QString words(const QString &text, int offsetMin)
{
    const auto s = parse(text);
    if (!s)
        return {};
    const QString &m = s->fields[0], &h = s->fields[1], &d = s->fields[2], &mo = s->fields[3], &w = s->fields[4];
    const QString custom = tr("Custom schedule");
    if (mo != u"*"_s)
        return custom;
    const bool everyDate = d == u"*"_s && w == u"*"_s;
    if (everyDate && h == u"*"_s) {
        if (m == u"*"_s)
            return tr("Every minute");
        if (const int n = everyNth(m); n > 0)
            return n == 1 ? tr("Every minute") : tr("Every %1 minutes").arg(n);
    }
    const int minute = plain(m);
    if (minute < 0)
        return custom;
    if (everyDate && h == u"*"_s) {
        const int past = ((minute + offsetMin) % 60 + 60) % 60;
        return past == 0 ? tr("Every hour") : tr("Every hour, at %1 past").arg(past);
    }
    if (everyDate) {
        if (const int n = everyNth(h); n > 0)
            return n == 1 ? tr("Every hour") : tr("Every %1 hours").arg(n);
    }
    const int hour = plain(h);
    if (hour < 0)
        return custom;
    int shift = 0;
    const int local = moved(hour * 60 + minute, offsetMin, &shift);
    if (everyDate)
        return tr("Every day at %1").arg(clock(local));
    if (d == u"*"_s)
        return weekWords(turned(s->weekdays, shift), clock(local));
    const int day = plain(d);
    if (day < 0 || w != u"*"_s)
        return custom;
    if (shift != 0 && (day > 28 || day + shift < 1 || day + shift > 28)) // it can land in another month
        return tr("On the %1 of every month at %2 UTC").arg(ordinal(day), clock(hour * 60 + minute));
    return tr("On the %1 of every month at %2").arg(ordinal(day + shift), clock(local));
}

QString build(const Choice &c, int offsetMin)
{
    if (c.every == Every::Minutes)
        return u"*/%1 * * * *"_s.arg(c.step);
    int shift = 0;
    const int utc = moved(c.hour * 60 + c.minute, -offsetMin, &shift);
    const QString m = QString::number(utc % 60), h = QString::number(utc / 60), any = u"*"_s;
    switch (c.every) {
    case Every::Hour:
        return cronText(QString::number(((c.minute - offsetMin) % 60 + 60) % 60), any, any, any);
    case Every::Day:
        return cronText(m, h, any, any);
    case Every::Weekdays:
        return cronText(m, h, any, weekField(turned(std::bitset<7>(0b0111110), shift)));
    case Every::Week:
        return cronText(m, h, any, QString::number((c.weekday + shift + 7) % 7));
    case Every::Month: {
        const int day = c.day + shift;
        if (shift != 0 && (c.day > 28 || day < 1 || day > 28))
            return {};
        return cronText(m, h, QString::number(day), any);
    }
    default:
        return {};
    }
}

Choice choiceOf(const QString &text, int offsetMin)
{
    Choice other;
    other.every = Every::Other;
    const auto s = parse(text);
    if (!s || s->fields[3] != u"*"_s)
        return other;
    const QString &m = s->fields[0], &h = s->fields[1], &d = s->fields[2], &w = s->fields[4];
    Choice c;
    if (const int n = everyNth(m); n > 0 && h == u"*"_s && d == u"*"_s && w == u"*"_s) {
        c.every = Every::Minutes;
        c.step = n;
        return c;
    }
    const int minute = plain(m), hour = plain(h);
    if (minute < 0)
        return other;
    if (h == u"*"_s && d == u"*"_s && w == u"*"_s) {
        c.every = Every::Hour;
        c.minute = ((minute + offsetMin) % 60 + 60) % 60;
        return c;
    }
    if (hour < 0)
        return other;
    int shift = 0;
    const int local = moved(hour * 60 + minute, offsetMin, &shift);
    c.hour = local / 60;
    c.minute = local % 60;
    if (d == u"*"_s && w == u"*"_s) {
        c.every = Every::Day;
    } else if (d == u"*"_s) {
        const std::bitset<7> set = turned(s->weekdays, shift);
        if (set.to_ulong() == 0b0111110) {
            c.every = Every::Weekdays;
        } else if (set.count() == 1) {
            c.every = Every::Week;
            for (int i = 0; i < 7; ++i)
                if (set.test(i))
                    c.weekday = i;
        } else {
            return other;
        }
    } else {
        const int day = plain(d);
        if (day < 0 || w != u"*"_s || (shift != 0 && (day > 28 || day + shift < 1 || day + shift > 28)))
            return other;
        c.every = Every::Month;
        c.day = day + shift;
    }
    return c;
}

} // namespace Taos::Apps::Cron
