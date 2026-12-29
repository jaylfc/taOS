// SPDX-License-Identifier: AGPL-3.0-or-later
// Changing events through the running app: drag, resize, keyboard, undo, next week, conflicts,
// repeating events, create and delete, and changes made somewhere else.
#include "calhost.h"
#include "calendarengine.h"

namespace {
const QString kStart = QStringLiteral("2026-12-29T10:00:00+00:00"), kEnd = QStringLiteral("2026-12-29T11:00:00+00:00");
}

class TstCalendarChanges : public QObject
{
    Q_OBJECT
    CalHost c;

    QJsonArray one() { return {CalHost::event(u"a"_s, u"Sync"_s, kStart, kEnd)}; }
    QJsonArray weekly()
    {
        return {CalHost::event(u"r"_s, u"Standup"_s, u"2026-12-22T09:00:00+00:00"_s, u"2026-12-22T09:30:00+00:00"_s,
                               {{u"rrule"_s, u"FREQ=WEEKLY;COUNT=5"_s}})};
    }
    bool becomes(const QString &id, const char *field, const QString &value)
    {
        const bool ok = waitFor([&] { return c.stored(id).value(QLatin1String(field)).toString() == value; }, 5000);
        if (!ok)
            qWarning() << field << "is" << c.stored(id).value(QLatin1String(field)).toString() << "not" << value;
        return ok;
    }

private Q_SLOTS:
    void initTestCase() { c.start(); }

    void dragMovesInQuarterHoursAndCtrlZTakesItBack()
    {
        c.open(one());
        const double row = c.rowHeight(), column = c.columnWidth();
        c.drag(c.need(u"cal.event.a"_s), 0, qRound(row * 1.1)); // 66 minutes: the nearest quarter is 11:00
        QVERIFY(becomes(u"a"_s, "start", u"2026-12-29T11:00:00+00:00"_s));
        QCOMPARE(c.stored(u"a"_s).value(u"end"_s).toString(), u"2026-12-29T12:00:00+00:00"_s);
        QCOMPARE(c.writes().last().value(u"body"_s).toObject().value(u"version"_s).toInt(), 1);
        QTest::qWait(250);
        c.drag(c.need(u"cal.event.a"_s), qRound(column), 0); // one day on
        QVERIFY(becomes(u"a"_s, "start", u"2026-12-30T11:00:00+00:00"_s));
        QTest::qWait(250);
        c.key(Qt::Key_Z, Qt::ControlModifier);
        QVERIFY(becomes(u"a"_s, "start", u"2026-12-29T11:00:00+00:00"_s));
        c.key(Qt::Key_Z, Qt::ControlModifier);
        QVERIFY(becomes(u"a"_s, "start", kStart));
    }

    void escapeCancelsADrag()
    {
        c.open(one());
        QQuickItem *e = c.need(u"cal.event.a"_s);
        const int writes = c.writes().size();
        const QPoint from = CalHost::middle(e);
        c.drag(e, 0, qRound(c.rowHeight() * 2), true);
        QVERIFY(c.need(u"cal.ghost"_s));
        c.key(Qt::Key_Escape);
        QTest::mouseRelease(c.window, Qt::LeftButton, {}, from + QPoint(0, qRound(c.rowHeight() * 2)));
        QTest::qWait(250);
        QCOMPARE(c.writes().size(), writes);
        QVERIFY(!c.item(u"cal.ghost"_s));
        QVERIFY(!c.item(u"cal.popover"_s));
    }

    void draggingTheLowerEdgeResizes()
    {
        c.open(one());
        QQuickItem *handle = c.need(u"cal.resize.a"_s);
        QVERIFY(handle);
        c.drag(handle, 0, qRound(c.rowHeight() * 0.5));
        QVERIFY(becomes(u"a"_s, "end", u"2026-12-29T11:30:00+00:00"_s));
        QCOMPARE(c.stored(u"a"_s).value(u"start"_s).toString(), kStart);
    }

    void theKeyboardMovesAndResizes()
    {
        c.open(one());
        QQuickItem *e = c.need(u"cal.event.a"_s);
        e->forceActiveFocus(Qt::TabFocusReason);
        c.key(Qt::Key_Down, Qt::AltModifier);
        QVERIFY(becomes(u"a"_s, "start", u"2026-12-29T10:15:00+00:00"_s));
        QTest::qWait(300);
        QVERIFY(c.need(u"cal.event.a"_s)->hasActiveFocus()); // the same block, still focused
        c.key(Qt::Key_Down, Qt::AltModifier | Qt::ShiftModifier);
        QVERIFY(becomes(u"a"_s, "end", u"2026-12-29T11:30:00+00:00"_s));
        QTest::qWait(300);
        c.key(Qt::Key_Right, Qt::AltModifier);
        QVERIFY(becomes(u"a"_s, "start", u"2026-12-30T10:15:00+00:00"_s));
        QTest::qWait(300);
        c.key(Qt::Key_Return);
        QVERIFY(c.need(u"cal.popover"_s));
        c.key(Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !c.item(u"cal.popover"_s); }));
    }

    void moveToNextWeekAsksTheControllerForSevenDays()
    {
        c.open(one());
        QVERIFY(c.click(u"cal.event.a"_s));
        QVERIFY(c.click(u"cal.popover.moveNextWeek"_s));
        QVERIFY(becomes(u"a"_s, "start", u"2027-01-05T10:00:00+00:00"_s));
        const QJsonObject call = c.writes().last();
        QCOMPARE(call.value(u"path"_s).toString(), u"/api/calendar/events/a/move"_s);
        QCOMPARE(call.value(u"body"_s).toObject().value(u"shift_days"_s).toInt(), 7);
        QVERIFY(c.click(u"cal.notice.undo"_s));
        QVERIFY(becomes(u"a"_s, "start", kStart));
    }

    void aNewDateAndTimeFromTheDetails()
    {
        c.open(one());
        QVERIFY(c.click(u"cal.event.a"_s));
        c.type(u"cal.popover.date"_s, u"2026-12-31"_s);
        c.type(u"cal.popover.start"_s, u"14:30"_s);
        c.type(u"cal.popover.end"_s, u"15:15"_s);
        QVERIFY(c.click(u"cal.popover.save"_s));
        QVERIFY(becomes(u"a"_s, "start", u"2026-12-31T14:30:00+00:00"_s));
        QCOMPARE(c.stored(u"a"_s).value(u"end"_s).toString(), u"2026-12-31T15:15:00+00:00"_s);
    }

    void aConflictSaysSoAndKeepsWhatWasTyped()
    {
        c.open(one());
        QVERIFY(c.click(u"cal.event.a"_s));
        QVERIFY(c.click(u"cal.popover.edit"_s));
        c.type(u"cal.editor.title"_s, u"My new title"_s);
        c.fake->config({{u"external"_s, QJsonObject{{u"op"_s, u"patch"_s}, {u"id"_s, u"a"_s},
                                                    {u"fields"_s, QJsonObject{{u"location"_s, u"Room 4"_s}}}}}});
        QTest::qWait(300);
        QVERIFY(c.click(u"cal.editor.save"_s));
        QQuickItem *error = c.need(u"cal.editor.error"_s);
        QVERIFY(error);
        QVERIFY(CalHost::text(error).contains(u"Someone else"_s));
        QCOMPARE(CalHost::text(c.need(u"cal.editor.title"_s)), u"My new title"_s);
        QCOMPARE(CalHost::text(c.need(u"cal.editor.place"_s)), u"Room 4"_s); // their change is shown
        c.shot(u"conflict-1440"_s);
        QCOMPARE(c.stored(u"a"_s).value(u"title"_s).toString(), u"Sync"_s);
        QVERIFY(c.click(u"cal.editor.save"_s));
        const bool saved = becomes(u"a"_s, "title", u"My new title"_s);
        if (!saved) {
            qWarning() << c.writes() << CalHost::text(c.item(u"cal.editor.error"_s));
        }
        QVERIFY(saved);
        QCOMPARE(c.stored(u"a"_s).value(u"location"_s).toString(), u"Room 4"_s);
    }

    void createInTheEditorThenDeleteAndUndo()
    {
        c.open({});
        QVERIFY(c.click(u"cal.newEvent"_s));
        c.type(u"cal.editor.title"_s, u"Review"_s);
        c.type(u"cal.editor.start"_s, u"13:00"_s);
        c.type(u"cal.editor.end"_s, u"14:00"_s);
        c.type(u"cal.editor.people"_s, u"Pat <pat@example.test>"_s);
        c.shot(u"editor-filled-1440"_s);
        QVERIFY(c.click(u"cal.editor.save"_s));
        QJsonObject made;
        QVERIFY(waitFor([&] {
            const QJsonArray all = c.stats().value(u"calendar_events"_s).toArray();
            made = all.isEmpty() ? QJsonObject() : all.first().toObject();
            return !made.isEmpty();
        }));
        QCOMPARE(made.value(u"start"_s).toString(), u"2026-12-29T13:00:00+00:00"_s);
        QCOMPARE(made.value(u"tzid"_s).toString(), u"Europe/London"_s);
        QCOMPARE(made.value(u"calendar_id"_s).toString(), u"work"_s);
        QCOMPARE(made.value(u"attendees"_s).toArray().first().toObject().value(u"email"_s).toString(),
                 u"pat@example.test"_s);
        const QString id = made.value(u"id"_s).toString();
        QVERIFY(c.click(u"cal.event."_s + id));
        QVERIFY(c.click(u"cal.popover.delete"_s));
        QVERIFY(waitFor([&] { return c.stored(id).value(u"deleted"_s).toBool(); }));
        QVERIFY(waitFor([&] { return !c.item(u"cal.event."_s + id); }));
        QVERIFY(c.click(u"cal.notice.undo"_s));
        QVERIFY(waitFor([&] { return !c.stored(id).value(u"deleted"_s).toBool(); }));
        QVERIFY(c.need(u"cal.event."_s + id));
    }

    void aRepeatingEventAsksWhichOnes()
    {
        c.open(weekly());
        QQuickItem *e = c.need(u"cal.event.r.20261229"_s);
        QVERIFY(e);
        const int writes = c.writes().size();
        c.drag(e, 0, qRound(c.rowHeight()));
        QVERIFY(c.need(u"cal.scope.one"_s));
        QCOMPARE(c.writes().size(), writes); // nothing before the answer
        QVERIFY(!c.item(u"cal.scope.later"_s)); // the controller cannot do "this and later"
        QVERIFY(c.click(u"cal.scope.one"_s));
        QVERIFY(waitFor([&] { return c.writes().size() > writes; }));
        const QJsonObject body = c.writes().last().value(u"body"_s).toObject();
        QCOMPARE(body.value(u"occurrence"_s).toString(), u"2026-12-29T09:00:00+00:00"_s);
        QCOMPARE(body.value(u"start"_s).toString(), u"2026-12-29T10:00:00+00:00"_s);
        QCOMPARE(c.stored(u"r"_s).value(u"start"_s).toString(), u"2026-12-22T09:00:00+00:00"_s);
    }

    void allOfARepeatingEventMoveTheSeriesByAsMuch()
    {
        c.open(weekly());
        QQuickItem *e = c.need(u"cal.event.r.20261229"_s);
        c.drag(e, 0, qRound(c.rowHeight()));
        QVERIFY(c.click(u"cal.scope.all"_s));
        QVERIFY(becomes(u"r"_s, "start", u"2026-12-22T10:00:00+00:00"_s));
        QCOMPARE(c.stored(u"r"_s).value(u"end"_s).toString(), u"2026-12-22T10:30:00+00:00"_s);
    }

    void deletingOneOccurrenceCanBeUndone()
    {
        c.open(weekly());
        QVERIFY(c.click(u"cal.event.r.20261229"_s));
        QVERIFY(c.click(u"cal.popover.delete"_s));
        QVERIFY(c.click(u"cal.scope.one"_s));
        QVERIFY(waitFor([&] { return c.stored(u"r"_s).value(u"exdates"_s).toArray().size() == 1; }));
        QVERIFY(waitFor([&] { return !c.item(u"cal.event.r.20261229"_s); }));
        c.key(Qt::Key_Z, Qt::ControlModifier);
        QVERIFY(waitFor([&] { return c.stored(u"r"_s).value(u"exdates"_s).toArray().isEmpty(); }));
        QVERIFY(c.need(u"cal.event.r.20261229"_s));
    }

    void aChangeFromElsewhereShowsWithoutMovingThePlaceOrTheEditor()
    {
        c.open(one(), 1440, 700);
        QQuickItem *grid = c.need(u"cal.grid"_s);
        grid->setProperty("contentY", 3 * c.rowHeight());
        QVERIFY(c.click(u"cal.newEvent"_s));
        c.type(u"cal.editor.title"_s, u"Half typed"_s);
        c.fake->config({{u"external"_s,
                         QJsonObject{{u"op"_s, u"create"_s},
                                     {u"fields"_s, CalHost::event(u"new"_s, u"From the phone"_s,
                                                                  u"2026-12-31T12:00:00+00:00"_s,
                                                                  u"2026-12-31T13:00:00+00:00"_s)}}}});
        QVERIFY(c.need(u"cal.event.new"_s));
        QCOMPARE(qRound(grid->property("contentY").toDouble()), qRound(3 * c.rowHeight()));
        QCOMPARE(CalHost::text(c.need(u"cal.editor.title"_s)), u"Half typed"_s);
    }
};

QTEST_MAIN(TstCalendarChanges)
#include "tst_calendar_changes.moc"
