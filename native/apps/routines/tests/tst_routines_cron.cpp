// SPDX-License-Identifier: AGPL-3.0-or-later
// Cron text, next time and words. Times are Unix seconds; the controller reads cron as UTC.
#include <QDateTime>
#include <QTimeZone>
#include <QtTest>

#include "cron.h"

using namespace Qt::StringLiterals;
namespace Cron = Taos::Apps::Cron;

namespace {
qint64 utc(int y, int m, int d, int h, int min)
{
    return QDateTime(QDate(y, m, d), QTime(h, min), QTimeZone::UTC).toSecsSinceEpoch();
}
} // namespace

class TstRoutinesCron : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void refusesWhatIsNotFiveValidFields()
    {
        for (const char *bad : {"", "daily", "* * * *", "* * * * * *", "60 * * * *", "0 24 * * *", "0 0 0 * *",
                                "0 0 * 13 *", "0 0 * * 8", "*/0 * * * *", "5-1 * * * *", "a * * * *"})
            QVERIFY2(!Cron::parse(QString::fromLatin1(bad)), bad);
        for (const char *good : {"* * * * *", "*/15 * * * *", "0 9 * * 1-5", "30 2 1,15 * *", "0 0 * jan mon", "0 0 * * 7"})
            QVERIFY2(Cron::parse(QString::fromLatin1(good)).has_value(), good);
    }
    void nextTime()
    {
        const qint64 now = utc(2026, 12, 28, 10, 7); // a Monday
        const auto n = [now](const char *s) { return Cron::next(*Cron::parse(QString::fromLatin1(s)), now); };
        QCOMPARE(n("*/15 * * * *"), utc(2026, 12, 28, 10, 15));
        QCOMPARE(n("0 9 * * *"), utc(2026, 12, 29, 9, 0));
        QCOMPARE(n("0 9 * * 1-5"), utc(2026, 12, 29, 9, 0));
        QCOMPARE(n("0 9 * * 0"), utc(2027, 1, 3, 9, 0));
        QCOMPARE(n("0 0 1 * *"), utc(2027, 1, 1, 0, 0));
        QCOMPARE(n("0 0 15 * 3"), utc(2026, 12, 30, 0, 0)); // the 15th OR a Wednesday
        QCOMPARE(n("0 0 31 2 *"), 0);
        QCOMPARE(n("7 10 * * *"), utc(2026, 12, 29, 10, 7)); // never the present minute
    }
    void wordsInUtc()
    {
        const auto w = [](const char *s) { return Cron::words(QString::fromLatin1(s), 0); };
        QCOMPARE(w("* * * * *"), u"Every minute"_s);
        QCOMPARE(w("*/5 * * * *"), u"Every 5 minutes"_s);
        QCOMPARE(w("0 * * * *"), u"Every hour"_s);
        QCOMPARE(w("20 * * * *"), u"Every hour, at 20 past"_s);
        QCOMPARE(w("0 */6 * * *"), u"Every 6 hours"_s);
        QCOMPARE(w("0 9 * * *"), u"Every day at 09:00"_s);
        QCOMPARE(w("0 8 * * 1-5"), u"Every weekday at 08:00"_s);
        QCOMPARE(w("0 10 * * 1"), u"Every Monday at 10:00"_s);
        QCOMPARE(w("0 10 * * 1,4"), u"Every Monday and Thursday at 10:00"_s);
        QCOMPARE(w("0 3 * * 0,6"), u"Saturdays and Sundays at 03:00"_s);
        QCOMPARE(w("0 2 1 * *"), u"On the 1st of every month at 02:00"_s);
        QCOMPARE(w("0 2 23 * *"), u"On the 23rd of every month at 02:00"_s);
        QCOMPARE(w("0 2 1 1 *"), u"Custom schedule"_s);
        QCOMPARE(w("nonsense"), QString());
    }
    void wordsAreInThePersonsTime()
    {
        QCOMPARE(Cron::words(u"0 9 * * *"_s, 60), u"Every day at 10:00"_s);
        QCOMPARE(Cron::words(u"0 23 * * 0-4"_s, 540), u"Every weekday at 08:00"_s);
        QCOMPARE(Cron::words(u"0 2 * * 1"_s, -300), u"Every Sunday at 21:00"_s);
        QCOMPARE(Cron::words(u"0 * * * *"_s, 330), u"Every hour, at 30 past"_s);
        // the day moves and a day of the month cannot follow it: say whose time it is
        QCOMPARE(Cron::words(u"0 23 1 * *"_s, 120), u"On the 2nd of every month at 01:00"_s);
        QCOMPARE(Cron::words(u"0 23 28 * *"_s, 120), u"On the 28th of every month at 23:00 UTC"_s);
        QCOMPARE(Cron::words(u"0 1 31 * *"_s, -120), u"On the 31st of every month at 01:00 UTC"_s);
    }
    void pickerBuildsUtc()
    {
        Cron::Choice c;
        c.every = Cron::Every::Weekdays;
        c.hour = 8;
        QCOMPARE(Cron::build(c, 0), u"0 8 * * 1-5"_s);
        QCOMPARE(Cron::build(c, 540), u"0 23 * * 0-4"_s);
        c.every = Cron::Every::Week;
        c.weekday = 0;
        c.hour = 22;
        QCOMPARE(Cron::build(c, -300), u"0 3 * * 1"_s);
        c.every = Cron::Every::Minutes;
        c.step = 30;
        QCOMPARE(Cron::build(c, 540), u"*/30 * * * *"_s);
        c.every = Cron::Every::Month;
        c.day = 1;
        c.hour = 1;
        QCOMPARE(Cron::build(c, 120), QString()); // the last day of the month before
        c.hour = 9;
        QCOMPARE(Cron::build(c, 120), u"0 7 1 * *"_s);
    }
    void aChoiceReadsBack()
    {
        for (const int offset : {0, 540, -300, 330}) {
            for (const auto every : {Cron::Every::Minutes, Cron::Every::Hour, Cron::Every::Day, Cron::Every::Weekdays,
                                     Cron::Every::Week, Cron::Every::Month}) {
                Cron::Choice c;
                c.every = every;
                c.hour = 12;
                c.minute = 45;
                c.weekday = 3;
                c.day = 10;
                const QString text = Cron::build(c, offset);
                const Cron::Choice back = Cron::choiceOf(text, offset);
                QCOMPARE(int(back.every), int(every));
                QCOMPARE(Cron::build(back, offset), text);
            }
        }
        QCOMPARE(int(Cron::choiceOf(u"0 2 1 1 *"_s, 0).every), int(Cron::Every::Other));
    }
};

QTEST_GUILESS_MAIN(TstRoutinesCron)
#include "tst_routines_cron.moc"
