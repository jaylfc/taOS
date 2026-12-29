// SPDX-License-Identifier: AGPL-3.0-or-later
// The week, day and month views through the running app: where events stand, days the clocks change,
// screen reader names and the keyboard.
#include "calhost.h"
#include "calendarengine.h"

class TstCalendarViews : public QObject
{
    Q_OBJECT
    CalHost c;

private Q_SLOTS:
    void initTestCase() { c.start(); }

    void overlappingEventsStandSideBySideInTheirDay()
    {
        c.open({CalHost::event(u"a"_s, u"Alpha"_s, u"2026-12-29T10:00:00+00:00"_s, u"2026-12-29T11:00:00+00:00"_s),
                CalHost::event(u"b"_s, u"Beta"_s, u"2026-12-29T10:30:00+00:00"_s, u"2026-12-29T11:30:00+00:00"_s),
                CalHost::event(u"c"_s, u"Gamma"_s, u"2026-12-31T10:00:00+00:00"_s, u"2026-12-31T12:00:00+00:00"_s)});
        QQuickItem *a = c.need(u"cal.event.a"_s), *b = c.need(u"cal.event.b"_s), *g = c.need(u"cal.event.c"_s);
        QVERIFY(a && b && g);
        const QRectF ra = CalHost::box(a), rb = CalHost::box(b), rg = CalHost::box(g);
        QVERIFY2(!ra.intersects(rb), "overlapping events cover each other");
        QCOMPARE(qRound(ra.width()), qRound(rb.width()));
        QVERIFY(rg.width() > ra.width() * 1.6); // alone in its day: full width
        QCOMPARE(qRound(rg.left() - ra.left()), qRound(2 * c.columnWidth())); // Tuesday and Thursday
        QVERIFY(qAbs(rb.top() - ra.top() - c.rowHeight() / 2) <= 2);
        QVERIFY(qAbs(rg.height() - 2 * c.rowHeight()) <= 3);
    }

    void allDayAndOverMidnight()
    {
        c.open({CalHost::event(u"night"_s, u"Deploy"_s, u"2026-12-29T22:00:00+00:00"_s, u"2026-12-30T02:00:00+00:00"_s),
                CalHost::event(u"hol"_s, u"Holiday"_s, u"2026-12-30"_s, u"2027-01-02"_s, {{u"all_day"_s, true}})});
        QQuickItem *first = c.need(u"cal.event.night"_s), *rest = c.need(u"cal.event.night+20261230"_s);
        QVERIFY(first && rest);
        QVERIFY(CalHost::box(rest).left() > CalHost::box(first).right() - 2);
        QQuickItem *bar = c.need(u"cal.allday.hol"_s);
        QVERIFY(bar);
        QVERIFY(qAbs(bar->width() - 3 * c.columnWidth()) < 12); // Wed, Thu, Fri: the end date is not a day of it
    }

    void daysTheClocksChangeHave23And25Hours()
    {
        c.open({CalHost::event(u"s"_s, u"Early"_s, u"2027-03-28T03:00:00+01:00"_s, u"2027-03-28T04:00:00+01:00"_s)});
        QObject *eng = c.engine();
        eng->setProperty("anchor", u"2027-03-28"_s);
        eng->setProperty("view", u"day"_s);
        QVERIFY(waitFor([&] { return eng->property("hourLabels").toStringList().size() == 23; }));
        QVERIFY(!eng->property("hourLabels").toStringList().contains(u"01:00"_s));
        QQuickItem *e = c.need(u"cal.event.s"_s), *grid = c.need(u"cal.rows"_s);
        QVERIFY(e && grid);
        // 00, 02, 03: the third row
        QVERIFY(qAbs(e->mapToItem(grid, QPointF()).y() - 2 * c.rowHeight()) <= 2);
        eng->setProperty("anchor", u"2026-10-25"_s);
        QVERIFY(waitFor([&] { return eng->property("hourLabels").toStringList().size() == 25; }));
        QCOMPARE(eng->property("hourLabels").toStringList().count(u"01:00"_s), 2);
    }

    void monthShowsWhatFitsAndSaysHowManyMore()
    {
        QJsonArray events;
        for (int i = 0; i < 7; ++i)
            events << CalHost::event(u"m%1"_s.arg(i), u"Item %1"_s.arg(i), u"2026-12-15T1%1:00:00+00:00"_s.arg(i),
                                     u"2026-12-15T1%1:30:00+00:00"_s.arg(i));
        c.open(events);
        c.key(Qt::Key_3);
        QQuickItem *cell = c.need(u"cal.month.2026-12-15"_s), *more = c.need(u"cal.more.2026-12-15"_s);
        QVERIFY(cell && more);
        const int shown = findItems(cell, [](QQuickItem *i) {
            return i->objectName().startsWith(u"cal.chip."_s) && i->isVisible();
        }).size();
        QVERIFY(shown > 0 && shown < 7);
        QCOMPARE(CalHost::text(more), u"%1 more"_s.arg(7 - shown));
        QVERIFY(CalHost::box(cell).contains(CalHost::box(more).center()));
        QTest::mouseClick(c.window, Qt::LeftButton, {}, CalHost::middle(more));
        QVERIFY(waitFor([&] { return c.engine()->property("view").toString() == u"day"_s; }));
        QVERIFY(c.need(u"cal.event.m6"_s));
    }

    void controlsCarryTheirNamesAndRoles()
    {
        c.open({CalHost::event(u"a"_s, u"Storage Sync"_s, u"2026-12-29T10:00:00+00:00"_s,
                               u"2026-12-29T11:00:00+00:00"_s,
                               {{u"attendees"_s, QJsonArray{QJsonObject{{u"name"_s, u"Sam Chen"_s},
                                                                        {u"email"_s, u"sam@example.test"_s}}}}})});
        QCOMPARE(CalHost::spoken(c.need(u"cal.event.a"_s)), u"Storage Sync 10:00-11:00 Tuesday Sam Chen"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.view.day"_s)), u"Day"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.view.week"_s)), u"Week"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.view.month"_s)), u"Month"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.nav.prev"_s)), u"Previous week"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.nav.next"_s)), u"Next week"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.nav.today"_s)), u"Today"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.newEvent"_s)), u"New Event"_s);
        QVERIFY(c.click(u"cal.event.a"_s));
        QCOMPARE(CalHost::spoken(c.need(u"cal.popover.moveNextWeek"_s)), u"Move to Next Week"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.popover.date"_s)), u"Event date"_s);
        QCOMPARE(CalHost::spoken(c.need(u"cal.popover.save"_s)), u"Save event"_s);
        QVERIFY(!c.item(u"cal.popover.email"_s)); // no mail app that could take it
    }

    void keyboardMovesBetweenViewsAndDays()
    {
        c.open({});
        QObject *eng = c.engine();
        QCOMPARE(eng->property("view").toString(), u"week"_s);
        c.key(Qt::Key_1);
        QCOMPARE(eng->property("view").toString(), u"day"_s);
        c.key(Qt::Key_Right);
        QCOMPARE(eng->property("anchor").toString(), u"2026-12-30"_s);
        c.key(Qt::Key_T);
        QCOMPARE(eng->property("anchor").toString(), u"2026-12-29"_s);
        c.key(Qt::Key_2);
        c.key(Qt::Key_Left);
        QCOMPARE(eng->property("anchor").toString(), u"2026-12-22"_s);
        c.key(Qt::Key_N);
        QVERIFY(c.need(u"cal.editor.title"_s));
        c.key(Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !c.item(u"cal.editor.title"_s); }));
    }

    void switchingACalendarOffHidesItsEvents()
    {
        c.open({CalHost::event(u"a"_s, u"Work thing"_s, u"2026-12-29T10:00:00+00:00"_s, u"2026-12-29T11:00:00+00:00"_s)});
        QVERIFY(c.need(u"cal.event.a"_s));
        QVERIFY(c.click(u"cal.calendar.work"_s));
        QVERIFY(waitFor([&] { return !c.item(u"cal.event.a"_s); }));
        QVERIFY(c.click(u"cal.calendar.work"_s));
        QVERIFY(c.need(u"cal.event.a"_s));
    }

    void phoneFaceKeepsEverythingOnScreenWithBigTargets()
    {
        c.open({CalHost::event(u"a"_s, u"A rather long title for a narrow screen to hold"_s,
                               u"2026-12-29T10:00:00+00:00"_s, u"2026-12-29T11:00:00+00:00"_s)},
               412, 915);
        QVERIFY(c.need(u"cal.phone"_s));
        QVERIFY(!c.item(u"cal.grid"_s));
        QStringList names{u"cal.newEvent"_s, u"cal.nav.today"_s, u"cal.nav.prev"_s, u"cal.nav.next"_s,
                          u"cal.day.a"_s};
        for (int i = 28; i <= 31; ++i)
            names << u"cal.strip.2026-12-%1"_s.arg(i);
        for (const QString &n : names) {
            QQuickItem *i = c.need(n);
            QVERIFY2(i, qPrintable(n));
            const QRectF r = CalHost::box(i);
            QVERIFY2(r.left() >= 0 && r.right() <= 412.5, qPrintable(n));
            const QPointF mid = r.center();
            const auto takes = [&](QPointF p) { return i->contains(i->mapFromScene(p)); };
            QVERIFY2(takes(mid + QPointF(0, 23)) && takes(mid - QPointF(0, 23)), qPrintable(n + u" is under 48 high"_s));
        }
        QVERIFY(c.click(u"cal.day.a"_s));
        QQuickItem *sheet = c.need(u"cal.popover"_s);
        QVERIFY(sheet);
        QVERIFY(waitFor([&] { return qAbs(CalHost::box(sheet).bottom() - 915) < 2; })); // from below
        for (const QString &n : {u"cal.popover.moveNextWeek"_s, u"cal.popover.edit"_s, u"cal.popover.delete"_s,
                                 u"cal.popover.save"_s}) {
            QQuickItem *i = c.need(n);
            QVERIFY2(i && CalHost::box(i).right() <= 412.5, qPrintable(n));
        }
    }

    void theCalendarSwitchesAreReachableOnThePhone()
    {
        c.open({CalHost::event(u"a"_s, u"Sync"_s, u"2026-12-29T10:00:00+00:00"_s, u"2026-12-29T11:00:00+00:00"_s)},
               412, 915);
        QVERIFY(c.need(u"cal.day.a"_s));
        QVERIFY(c.click(u"cal.calendars"_s));
        QTest::qWait(300);
        QVERIFY(c.click(u"cal.calendar.work"_s));
        QVERIFY(waitFor([&] { return !c.item(u"cal.day.a"_s); }));
        QVERIFY(c.click(u"cal.calendar.work"_s)); // left as it was found: the choice is remembered
    }

    void theDetailsCardStaysInsideTheWindow()
    {
        c.open({CalHost::event(u"a"_s, u"Late"_s, u"2026-12-29T16:00:00+00:00"_s, u"2026-12-29T17:00:00+00:00"_s)});
        QVERIFY(c.click(u"cal.event.a"_s));
        QQuickItem *card = c.need(u"cal.popover"_s);
        QVERIFY(card);
        QTest::qWait(300);
        QVERIFY(CalHost::box(card).bottom() <= c.window->height());
        QVERIFY(CalHost::box(card).right() <= c.window->width());
        QVERIFY(CalHost::box(card).top() >= 0);
    }

    void theDatePickerTurnsTheMonthAndStaysInTheWindow()
    {
        for (const QSize size : {QSize(1440, 900), QSize(412, 915)}) {
            c.open({CalHost::event(u"a"_s, u"Late"_s, u"2026-12-29T16:00:00+00:00"_s, u"2026-12-29T17:00:00+00:00"_s)},
                   size.width(), size.height());
            const bool phone = size.width() < 720;
            QVERIFY(c.click(phone ? u"cal.day.a"_s : u"cal.event.a"_s));
            QTest::qWait(300);
            QVERIFY(c.click(u"cal.popover.date.pick"_s));
            QTest::qWait(300);
            QQuickItem *day = c.need(u"cal.pick.2026-12-31"_s);
            QVERIFY(day);
            if (phone) {
                QVERIFY(day->height() >= 48 && day->width() >= 48);
                QVERIFY(c.need(u"cal.pick.next"_s)->height() >= 48);
            }
            QVERIFY(c.click(u"cal.pick.next"_s));
            QQuickItem *last = c.need(u"cal.pick.2027-02-07"_s);
            QVERIFY(last);
            QVERIFY(CalHost::box(last).bottom() <= size.height());
            QVERIFY(CalHost::box(last).right() <= size.width());
            c.shot(phone ? u"picker-412"_s : u"picker-1440"_s);
            QVERIFY(c.click(u"cal.pick.2027-01-05"_s));
            QCOMPARE(CalHost::text(c.need(u"cal.popover.date"_s)), u"Tue 5 Jan 2027"_s);
        }
    }

};

QTEST_MAIN(TstCalendarViews)
#include "tst_calendar_views.moc"
