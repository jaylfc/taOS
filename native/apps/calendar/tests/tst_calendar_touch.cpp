// SPDX-License-Identifier: AGPL-3.0-or-later
// Calendar: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "calhost.h"
#include "touchwalk.h"

class TstCalendarTouch : public QObject
{
    Q_OBJECT
    CalHost c;

    void open(const QJsonArray &events)
    {
        c.open(events, 540, 1200);
        touch::toPhone(c.window);
        QVERIFY(c.need(u"cal.phone"_s));
    }
    QJsonArray day()
    {
        return {CalHost::event(u"a"_s, u"Design sync"_s, u"2026-12-29T10:00:00+00:00"_s, u"2026-12-29T11:00:00+00:00"_s,
                               {{u"attendees"_s, QJsonArray{QJsonObject{{u"name"_s, u"Sam"_s}, {u"email"_s, u"sam@example.test"_s}}}}}),
                CalHost::event(u"r"_s, u"Stand-up"_s, u"2026-12-29T09:00:00+00:00"_s, u"2026-12-29T09:30:00+00:00"_s,
                               {{u"rrule"_s, u"FREQ=DAILY;COUNT=5"_s}})};
    }

private Q_SLOTS:
    void initTestCase()
    {
        c.start();
        open(day());
        const QString error = touch::controls(qmlEngine(c.window));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }

    void list()
    {
        open(day());
        TOUCH_PAGE(c.window, "calendar", u"day"_s);
    }
    void details()
    {
        open(day());
        QVERIFY(c.click(u"cal.day.a"_s));
        QVERIFY(c.need(u"cal.popover.save"_s));
        QTest::qWait(300);
        TOUCH_PAGE(c.window, "calendar", u"details"_s);
    }
    void picker()
    {
        open(day());
        QVERIFY(c.click(u"cal.day.a"_s));
        QTest::qWait(300);
        QVERIFY(c.click(u"cal.popover.date.pick"_s));
        QVERIFY(c.need(u"cal.pick.next"_s));
        QTest::qWait(300);
        TOUCH_PAGE(c.window, "calendar", u"picker"_s);
    }
    void editor()
    {
        open({});
        QVERIFY(c.click(u"cal.newEvent"_s));
        QVERIFY(c.need(u"cal.editor.save"_s));
        QTest::qWait(300);
        TOUCH_PAGE(c.window, "calendar", u"editor"_s);
    }
    void repeat_question()
    {
        open(day());
        QVERIFY(c.click(u"cal.day.r.20261229"_s));
        QVERIFY(c.click(u"cal.popover.delete"_s));
        QVERIFY(c.need(u"cal.scope.one"_s));
        QTest::qWait(300);
        TOUCH_PAGE(c.window, "calendar", u"repeat"_s);
    }
    void calendars()
    {
        open(day());
        QVERIFY(c.click(u"cal.calendars"_s));
        QVERIFY(c.need(u"cal.calendar.work"_s));
        QTest::qWait(300);
        TOUCH_PAGE(c.window, "calendar", u"calendars"_s);
    }
    void notice()
    {
        open(day());
        QVERIFY(c.click(u"cal.day.a"_s));
        QVERIFY(c.click(u"cal.popover.delete"_s));
        QVERIFY(c.need(u"cal.notice.undo"_s));
        QTest::qWait(300);
        TOUCH_PAGE(c.window, "calendar", u"notice"_s);
    }
    void empty()
    {
        open({});
        TOUCH_PAGE(c.window, "calendar", u"empty"_s);
    }
    void signed_out()
    {
        open({});
        c.host->session().signOut();
        QVERIFY(c.need(u"signIn"_s));
        QTest::qWait(300);
        TOUCH_PAGE(c.window, "calendar", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstCalendarTouch)
#include "tst_calendar_touch.moc"
