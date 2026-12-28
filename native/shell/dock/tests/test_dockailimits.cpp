// SPDX-License-Identifier: AGPL-3.0-or-later
// The AI limits island's numbers: DockMetrics against a fake controller, with a clock the test controls.
#include <QDBusConnection>
#include <QLocale>
#include <QTemporaryDir>
#include <QtTest>

#include <memory>

#include "dockmetrics.h"
#include "limitsfake.h"

using namespace Qt::StringLiterals;
using namespace LimitsFake;

namespace {
struct Rig {
    QTemporaryDir dir;
    Controller srv;
    qint64 clock = now();
    std::unique_ptr<DockMetrics> m;
    Rig() {
        if (!srv.start(dir.path())) qFatal("no fake controller");
        m = std::make_unique<DockMetrics>(QDBusConnection(u"limits-none"_s));
        m->setRuntimeDir(dir.path());
        m->setClock([this] { return clock; });
    }
    void show() { m->setLocked(false); m->setVisible(true); }
    // One poll, answered and taken in.
    bool poll() {
        const int before = srv.limitsAsked();
        m->pollController();
        return QTest::qWaitFor([&] { return srv.limitsAsked() > before && !m->limitsRequestInFlight(); }, 3000);
    }
    bool load(const QJsonArray &plans) { srv.body = answer(plans); srv.status = 200; return poll(); }
    QString text() const { return m->property("limitsText").toString(); }
    int outer() const { return m->limitsPrimaryPercent(); }
    int inner() const { return m->limitsSecondaryPercent(); }
    bool shown() const { return m->limitsAvailable(); }
};
}  // namespace

class DockAiLimitsTest : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() { QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedKingdom)); }

    void noPlanOnePlanTwoPlans() {
        Rig r;
        r.show();
        QVERIFY(r.load({}));
        QVERIFY(!r.shown());
        QVERIFY(r.load({week(u"Claude"_s, 63)}));
        QVERIFY(r.shown());
        QCOMPARE(r.outer(), 63);
        QCOMPARE(r.inner(), -1);
        // two: outer and inner in the order of the answer, not by size
        QVERIFY(r.load({week(u"Claude"_s, 63), week(u"Codex"_s, 12)}));
        QCOMPARE(r.outer(), 63);
        QCOMPARE(r.inner(), 12);
        QVERIFY(r.load({}));
        QVERIFY(!r.shown());
        QCOMPARE(r.text(), QString());
    }

    void threePlansShowTheTwoWithTheLeastLeftInAnswerOrder() {
        Rig r;
        r.show();
        QVERIFY(r.load({week(u"Claude"_s, 30), week(u"Codex"_s, 80), week(u"Antigravity"_s, 20)}));
        QCOMPARE(r.outer(), 30);
        QCOMPARE(r.inner(), 20);
        QCOMPARE(r.text().split(u'\n').size(), 3);   // the tip says all of them
        QVERIFY(r.text().contains(u"Codex: week 80 % left"_s));
    }

    void anythingButAGoodAnswerHidesAndForgets_data() {
        QTest::addColumn<int>("status");
        QTest::addColumn<QByteArray>("body");
        const QByteArray good = answer({week(u"Claude"_s, 63)});
        QTest::newRow("404") << 404 << good;
        QTest::newRow("401") << 401 << good;
        QTest::newRow("500") << 500 << good;
        QTest::newRow("redirect") << 302 << good;
        QTest::newRow("not JSON") << 200 << QByteArray("<html>sign in</html>");
        QTest::newRow("a list") << 200 << QByteArray("[1,2]");
        QTest::newRow("no plans key") << 200 << QByteArray("{\"on\":true}");
        QTest::newRow("empty list") << 200 << answer({});
        QTest::newRow("no number") << 200 << QByteArray(
            "{\"plans\":[{\"name\":\"Claude\",\"windows\":[{\"kind\":\"week\",\"left_percent\":\"63\",\"resets_at\":1900000000}]}]}");
    }
    void anythingButAGoodAnswerHidesAndForgets() {
        QFETCH(int, status);
        QFETCH(QByteArray, body);
        Rig r;
        r.show();
        QVERIFY(r.load({week(u"Claude"_s, 63)}));
        QVERIFY(r.shown());
        r.srv.status = status;
        r.srv.body = body;
        QVERIFY(r.poll());
        QVERIFY(!r.shown());
        QCOMPARE(r.text(), QString());
        r.m->refreshLimits();   // nothing is kept to come back from
        QVERIFY(!r.shown());
    }

    void aBadPlanIsDroppedAlone() {
        Rig r;
        r.show();
        QVERIFY(r.load({QJsonObject{{u"name"_s, u"Broken"_s}}, week(u"Codex"_s, 41)}));
        QCOMPARE(r.outer(), 41);
        QCOMPARE(r.inner(), -1);
        QVERIFY(!r.text().contains(u"Broken"_s));
    }

    void noAnswerAtAllHides() {
        Rig r;
        r.show();
        QVERIFY(r.load({week(u"Claude"_s, 63)}));
        QVERIFY(r.shown());
        r.srv.server.close();
        r.m->pollController();
        QTRY_VERIFY_WITH_TIMEOUT(!r.shown(), 6000);
    }

    void signedOutForgets() {
        Rig r;
        r.show();
        QVERIFY(r.load({week(u"Claude"_s, 63)}));
        QVERIFY(r.shown());
        r.srv.hold = true;          // an answer for the old session is still on its way
        r.m->pollController();
        QTRY_COMPARE_WITH_TIMEOUT(r.srv.held.size(), 1, 3000);
        QVERIFY(QFile::remove(r.dir.path() + u"/taos/session"_s));
        r.m->pollController();
        QVERIFY(!r.shown());
        Controller::reply(r.srv.held.first(), 200, answer({week(u"Claude"_s, 63)}));
        QTest::qWait(100);
        QVERIFY(!r.shown());
    }

    void signedOutDropsTheAgentsAnswerStillOnItsWay() {
        Rig r;
        r.srv.holdAgents = true;
        r.show();
        QTRY_COMPARE_WITH_TIMEOUT(r.srv.heldAgents.size(), 1, 3000);
        QVERIFY(QFile::remove(r.dir.path() + u"/taos/session"_s));
        r.m->pollController();
        QVERIFY(!r.m->agentsRequestInFlight());
        Controller::reply(r.srv.heldAgents.first(), 200, "{\"agents\":[{\"name\":\"a\",\"mood\":\"working\"}],\"working\":1}");
        QTest::qWait(200);
        QVERIFY(!r.m->agentsAvailable());
    }

    void aWindowThatRunsOutBetweenTwoPolls() {
        Rig r;
        r.show();
        const qint64 soon = r.clock + 600;
        // Claude's 5 hours are the tight window; Codex's week ends soon while its 5 hours still run
        QVERIFY(r.load({plan(u"Claude"_s, {window(u"5h"_s, 10, soon), window(u"week"_s, 63, friday())}),
                        plan(u"Codex"_s, {window(u"5h"_s, 50, friday()), window(u"week"_s, 25, soon + 600)})}));
        QCOMPARE(r.outer(), 10);
        QCOMPARE(r.inner(), 25);
        const int asked = r.srv.limitsAsked();
        r.clock = soon;              // the reset time itself counts as passed
        r.m->refreshLimits();
        QCOMPARE(r.outer(), 63);     // the plan stays with its week
        QVERIFY(!r.text().contains(u"5 hours 10"_s));
        r.clock = soon + 600;        // a passed week takes the whole plan, its 5 hours too
        r.m->refreshLimits();
        QVERIFY(r.shown());
        QCOMPARE(r.inner(), -1);
        QVERIFY(!r.text().contains(u"Codex"_s));
        r.clock = friday();
        r.m->refreshLimits();
        QVERIFY(!r.shown());
        QCOMPARE(r.srv.limitsAsked(), asked);
    }

    void theRingsArePickedAgainWhenOneOfThreeRunsOut() {
        Rig r;
        r.show();
        QVERIFY(r.load({week(u"Claude"_s, 70), plan(u"Codex"_s, {window(u"5h"_s, 5, r.clock + 60)}), week(u"Antigravity"_s, 40)}));
        QCOMPARE(r.outer(), 5);
        QCOMPARE(r.inner(), 40);
        r.clock += 60;
        r.m->refreshLimits();
        QCOMPARE(r.outer(), 70);
        QCOMPARE(r.inner(), 40);
    }

    void theDocksOwnTimerTakesAPassedWindowAway() {
        Rig r;
        r.show();
        QVERIFY(r.load({plan(u"Claude"_s, {window(u"week"_s, 63, r.clock + 1)})}));
        QVERIFY(r.shown());
        r.srv.hold = true;   // no further answer
        r.clock += 1;
        QTRY_VERIFY_WITH_TIMEOUT(!r.shown(), 4000);   // well before the 15 s poll
    }

    void everyWindowSaysItsOwnResetAndTodayOnlyTheTime() {
        Rig r;
        r.show();
        QVERIFY(r.load({plan(u"Claude"_s, {window(u"5h"_s, 88, r.clock + 3600), window(u"week"_s, 63, friday())})}));
        QCOMPARE(r.text(), u"Claude: week 63 % left, resets Fri 12:25; 5 hours 88 % left, resets 13:00"_s);
        // today is the person's calendar day: a reset after midnight names its day, a week reset today only its time
        QVERIFY(r.load({plan(u"Codex"_s, {window(u"5h"_s, 40, r.clock + 12 * 3600)})}));
        QCOMPARE(r.text(), u"Codex: 5 hours 40 % left, resets Tue 00:00"_s);
        QVERIFY(r.load({plan(u"Codex"_s, {window(u"week"_s, 40, r.clock + 5 * 3600)})}));
        QCOMPARE(r.text(), u"Codex: week 40 % left, resets 17:00"_s);
    }

    void anOldReadingSaysWhen_data() {
        QTest::addColumn<int>("age");
        QTest::addColumn<QString>("says");
        QTest::newRow("fresh") << 0 << QString();
        QTest::newRow("30 minutes") << 1800 << QString();
        QTest::newRow("31 minutes") << 1860 << u", seen 31 minutes ago"_s;
        QTest::newRow("1 hour") << 3700 << u", seen 1 hour ago"_s;
        QTest::newRow("3 hours") << 3 * 3600 << u", seen 3 hours ago"_s;
        QTest::newRow("1 day") << 90000 << u", seen 1 day ago"_s;
        QTest::newRow("2 days") << 2 * 86400 << u", seen 2 days ago"_s;
    }
    void anOldReadingSaysWhen() {
        QFETCH(int, age);
        QFETCH(QString, says);
        Rig r;
        r.show();
        QVERIFY(r.load({plan(u"Claude"_s, {window(u"week"_s, 63, friday())}, r.clock - age)}));
        QCOMPARE(r.text(), u"Claude: week 63 % left, resets Fri 12:25"_s + says);
    }

    void aNameFromOutsideStaysOneShortLine() {
        Rig r;
        r.show();
        QVERIFY(r.load({week(u"A\nB\t"_s + QString(200, u'x'), 63)}));
        QCOMPARE(r.text().split(u'\n').size(), 1);
        QVERIFY(r.text().size() < 100);
    }

    void nothingIsAskedWhileHiddenOrLocked() {
        Rig r;
        r.srv.body = answer({week(u"Claude"_s, 63)});
        r.m->pollController();                              // neither shown nor unlocked
        r.m->setVisible(true);                              // shown, still locked
        r.m->pollController();
        r.m->setVisible(false);
        r.m->setLocked(false);                              // unlocked, hidden
        r.m->pollController();
        QTest::qWait(100);
        QCOMPARE(r.srv.asked.size(), 0);
        r.m->setVisible(true);
        QTRY_VERIFY_WITH_TIMEOUT(r.shown(), 3000);
        QCOMPARE(r.srv.limitsAsked(), 1);
        r.m->setLocked(true);
        r.m->pollController();
        QTest::qWait(100);
        QCOMPARE(r.srv.limitsAsked(), 1);
    }

    void onlyOneRequestAtATime() {
        Rig r;
        r.srv.hold = true;
        r.show();
        r.m->pollController();
        r.m->pollController();
        QTRY_COMPARE_WITH_TIMEOUT(r.srv.limitsAsked(), 1, 3000);
        QTest::qWait(100);
        QCOMPARE(r.srv.limitsAsked(), 1);
    }
};

QTEST_MAIN(DockAiLimitsTest)
#include "test_dockailimits.moc"
