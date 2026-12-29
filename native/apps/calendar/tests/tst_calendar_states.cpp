// SPDX-License-Identifier: AGPL-3.0-or-later
// Empty, controller away, refused, signed out, and the locale's week and clock.
#include "calhost.h"
#include "calendarengine.h"

class TstCalendarStates : public QObject
{
    Q_OBJECT
    CalHost c;

    QJsonArray one()
    {
        return {CalHost::event(u"a"_s, u"Sync"_s, u"2026-12-29T15:00:00+00:00"_s, u"2026-12-29T16:00:00+00:00"_s)};
    }

private Q_SLOTS:
    void initTestCase() { c.start(); }

    void anEmptyWeekSaysHowToFillIt()
    {
        c.open({});
        QQuickItem *state = c.need(u"cal.empty"_s);
        QVERIFY(state);
        QVERIFY(CalHost::spoken(state).contains(u"New Event"_s));
    }

    void controllerAwayKeepsWhatWasLoadedAndSaysSo()
    {
        c.open(one());
        QVERIFY(!c.item(u"cal.banner"_s));
        c.fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/calendar/"_s}, {u"status"_s, 503},
                                                {u"times"_s, 1000}}}});
        QMetaObject::invokeMethod(c.engine(), "refresh");
        QQuickItem *banner = c.need(u"cal.banner"_s);
        QVERIFY(banner);
        QVERIFY(c.item(u"cal.event.a"_s));
        c.fake->config({{u"fail"_s, QJsonValue()}});
        QVERIFY(waitFor([&] { return !c.item(u"cal.banner"_s); })); // it tries again by itself
    }

    void aRefusalIsNotAnEmptyCalendar()
    {
        c.open(one());
        c.fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/calendar/"_s}, {u"status"_s, 403},
                                                {u"times"_s, 100}}}});
        QMetaObject::invokeMethod(c.engine(), "refresh");
        QVERIFY(c.need(u"cal.refused"_s));
        QVERIFY(!c.item(u"cal.event.a"_s));
        QVERIFY(!c.item(u"cal.empty"_s));
    }

    void aRefusedWriteSaysSo()
    {
        c.open(one());
        QQuickItem *e = c.need(u"cal.event.a"_s);
        c.fake->config({{u"calendar_fail_write"_s, 403}});
        e->forceActiveFocus(Qt::TabFocusReason);
        c.key(Qt::Key_Down, Qt::AltModifier);
        QQuickItem *notice = c.need(u"cal.notice"_s);
        QVERIFY(notice);
        QVERIFY(CalHost::spoken(notice).startsWith(u"Not saved"_s));
    }

    void theWeekStartsAndTheClockReadsAsTheLocaleSays()
    {
        c.open(one());
        QCOMPARE(c.engine()->property("weekdays").toStringList().first(), u"M"_s);
        QVERIFY(c.engine()->property("hourLabels").toStringList().contains(u"15:00"_s));
        QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedStates));
        c.open(one());
        QCOMPARE(c.engine()->property("weekdays").toStringList().first(), u"S"_s);
        QVERIFY(c.engine()->property("hourLabels").toStringList().join(u'|').contains(u"3 PM"_s));
        QTest::qWait(200);
        c.shot(u"week-1440-en-us"_s);
        QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedKingdom));
    }

    void signedOutShowsTheSignInForm()
    {
        c.open(one());
        c.host->session().signOut();
        QVERIFY(c.need(u"signIn"_s));
        QVERIFY(!c.item(u"cal.event.a"_s));
    }
};

QTEST_MAIN(TstCalendarStates)
#include "tst_calendar_states.moc"
