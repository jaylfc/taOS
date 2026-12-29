// SPDX-License-Identifier: AGPL-3.0-or-later
// Pace, load levels and the "nearly used up" warning: DockMetrics against a fake controller with a clock the test
// controls, and a fake notification server on a private bus.
#include <QDBusConnection>
#include <QTemporaryDir>
#include <QtTest>

#include <memory>

#include "ailimits_pace.h"
#include "dockmetrics.h"
#include "fakebus.h"
#include "limitsfake.h"
#include "limitswarn.h"

using namespace Qt::StringLiterals;
using namespace LimitsFake;

class FakeNotifications : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.Notifications")
public:
    QStringList got;   // "summary|body"
public slots:
    uint Notify(const QString &, uint, const QString &, const QString &summary, const QString &body, const QStringList &,
                const QVariantMap &, int) {
        got << summary + u'|' + body;
        return uint(got.size());
    }
};

namespace {
constexpr qint64 kFive = 5 * 3600, kWeek = 7 * 86400;

struct Rig {
    QTemporaryDir dir;
    Controller srv;
    PrivateBus bus;
    FakeNotifications server;
    QDBusConnection service = QDBusConnection(QString());
    qint64 clock = now();
    std::unique_ptr<DockMetrics> m;
    std::unique_ptr<LimitsWarner> warn;
    int n = 0;

    Rig(bool notifications = true) {
        if (!srv.start(dir.path()) || !bus.start()) qFatal("no fakes");
        service = bus.connect(u"notify-service"_s);
        service.registerObject(u"/org/freedesktop/Notifications"_s, &server, QDBusConnection::ExportAllSlots);
        if (notifications) serve();
        start();
    }
    ~Rig() {
        warn.reset();
        m.reset();
        QDBusConnection::disconnectFromBus(u"notify-service"_s);
        for (int i = 1; i <= n; ++i) QDBusConnection::disconnectFromBus(u"warn-%1"_s.arg(i));
    }
    void serve() { service.registerService(u"org.freedesktop.Notifications"_s); }
    // A dock starting: new objects over the same state file.
    void start() {
        warn.reset();
        m = std::make_unique<DockMetrics>(QDBusConnection(u"limits-none"_s));
        m->setRuntimeDir(dir.path());
        m->setClock([this] { return clock; });
        warn = std::make_unique<LimitsWarner>(m.get(), bus.connect(u"warn-%1"_s.arg(++n)), dir.filePath(u"limits.json"_s));
        m->setLocked(false);
        m->setVisible(true);
        (void)QTest::qWaitFor([&] { return !m->limitsRequestInFlight(); }, 3000);
    }
    void load(const QJsonArray &plans) {
        srv.body = answer(plans);
        const int before = srv.limitsAsked();
        m->pollController();
        (void)QTest::qWaitFor([&] { return srv.limitsAsked() > before && !m->limitsRequestInFlight(); }, 3000);
        QTest::qWait(120);   // the notification's answer
    }
    // The 5 hour window of one plan, `left` percent, resetting in `in` seconds, seen `age` seconds ago.
    QJsonObject five(int left, qint64 in = 7200, qint64 age = 60, const QString &name = u"Claude"_s) const {
        return plan(name, {window(u"5h"_s, left, clock + in)}, clock - age);
    }
};

AiLimits::Plan onePlan(int left, qint64 resets, qint64 seen, bool week = false) {
    AiLimits::Plan p;
    p.name = u"Claude"_s;
    p.left = left;
    p.seenAt = seen;
    p.tightIsWeek = week;
    p.windows << AiLimits::Window{week, left, resets};
    return p;
}
}  // namespace

class DockAiLimitsWarnTest : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() { QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedKingdom)); }

    void pace_data() {
        QTest::addColumn<bool>("week");
        QTest::addColumn<int>("left");
        QTest::addColumn<qint64>("elapsed");   // of the window, when the figure was seen
        QTest::addColumn<qint64>("age");
        QTest::addColumn<bool>("known");
        QTest::addColumn<qint64>("outAfter");  // seconds after the window's start; 0: nothing said
        const qint64 h = 3600;
        QTest::newRow("fast") << false << 40 << 2 * h << qint64(0) << true << qint64(2 * h * 100 / 60);
        QTest::newRow("slow") << false << 80 << 3 * h << qint64(0) << true << qint64(0);
        QTest::newRow("window just began") << false << 40 << qint64(1799) << qint64(0) << false << qint64(0);
        QTest::newRow("hardly used") << false << 96 << 2 * h << qint64(0) << false << qint64(0);
        QTest::newRow("old figure") << false << 40 << 2 * h << qint64(1801) << false << qint64(0);
        QTest::newRow("used up") << false << 0 << 2 * h << qint64(0) << false << qint64(0);
        QTest::newRow("week fast") << true << 30 << qint64(2 * 86400) << qint64(600) << true << qint64(2 * 86400 * 100 / 70);
        QTest::newRow("week too early") << true << 30 << qint64(86400 / 2) << qint64(0) << false << qint64(0);
    }
    void pace() {
        QFETCH(bool, week);
        QFETCH(int, left);
        QFETCH(qint64, elapsed);
        QFETCH(qint64, age);
        QFETCH(bool, known);
        QFETCH(qint64, outAfter);
        const qint64 start = now() - age - elapsed, resets = start + (week ? kWeek : kFive);
        const AiLimits::Plan p = onePlan(left, resets, now() - age, week);
        const AiLimits::Pace got = AiLimits::pace(p, p.windows.first(), now());
        QCOMPARE(got.even, int((resets - now()) * 100 / (week ? kWeek : kFive)));
        QCOMPARE(got.known, known);
        QCOMPARE(got.runsOutAt, outAfter ? start + outAfter : qint64(0));
    }

    void onlyTheWindowWhoseAgeIsKnownIsGuessed() {
        AiLimits::Plan p = onePlan(40, now() + 3 * 3600, now());   // the 5 hour window is the tight one
        p.windows.prepend({true, 50, now() + 3 * 86400});
        const AiLimits::Pace week = AiLimits::pace(p, p.windows.first(), now());
        QCOMPARE(week.even, 42);
        QVERIFY(!week.known);
        QCOMPARE(week.runsOutAt, 0);
        p.seenAt = 0;   // not said: no age, no guess
        QVERIFY(AiLimits::old(p, now()));
        QVERIFY(!AiLimits::pace(p, p.windows.last(), now()).known);
    }

    void levelsWarnAbove80UsedAndAreBadAbove92() {
        QCOMPARE(AiLimits::level(20, false), u"ok"_s);
        QCOMPARE(AiLimits::level(19, false), u"warn"_s);
        QCOMPARE(AiLimits::level(8, false), u"warn"_s);
        QCOMPARE(AiLimits::level(7, false), u"bad"_s);
        QCOMPARE(AiLimits::level(60, true), u"warn"_s);
    }

    void oneWarningPerWindowAlsoAfterARestart() {
        Rig r;
        const qint64 resets = r.clock + 7200;
        r.load({r.five(30)});
        QCOMPARE(r.server.got.size(), 0);
        r.load({r.five(6)});
        QCOMPARE(r.server.got.size(), 1);
        QCOMPARE(r.server.got.first(), u"Claude is nearly used up|5 hours: 6 % left, resets in 2 hours."_s);
        r.load({r.five(4)});
        QCOMPARE(r.server.got.size(), 1);
        r.load({plan(u"Claude"_s, {window(u"5h"_s, 3, resets + 200)}, r.clock)});   // the reset moved a little
        QCOMPARE(r.server.got.size(), 1);
        r.start();
        r.load({r.five(2)});
        QCOMPARE(r.server.got.size(), 1);
        // the week of the same plan is another window
        r.load({plan(u"Claude"_s, {window(u"week"_s, 1, r.clock + 3 * 86400), window(u"5h"_s, 2, resets)}, r.clock)});
        QCOMPARE(r.server.got.size(), 2);
        QVERIFY(r.server.got.last().contains(u"Week: 1 % left"_s));
    }

    void oneNoteWhenItIsBack() {
        Rig r;
        r.load({r.five(5, 600)});
        QCOMPARE(r.server.got.size(), 1);
        r.clock += 599;
        r.load({});   // the plan is gone before its reset: that proves nothing
        QCOMPARE(r.server.got.size(), 1);
        r.clock += 2;
        r.load({});
        QCOMPARE(r.server.got.size(), 2);
        QCOMPARE(r.server.got.last(), u"Claude is back|The 5 hour window has reset."_s);
        r.load({});
        r.start();
        r.load({});
        QCOMPARE(r.server.got.size(), 2);
    }

    void moreLeftInTheSameWindowIsBackToo() {
        Rig r;
        const qint64 resets = r.clock + 7200;
        r.load({r.five(5)});
        r.load({plan(u"Claude"_s, {window(u"5h"_s, 60, resets)}, r.clock)});
        QCOMPARE(r.server.got.size(), 2);
        QCOMPARE(r.server.got.last(), u"Claude is back|5 hours: 60 % left."_s);
    }

    void aNoteADayLateIsDropped() {
        Rig r;
        r.load({r.five(5, 600)});
        r.clock += 600 + LimitsWarner::kLateS + 1;
        r.load({});
        QCOMPARE(r.server.got.size(), 1);
    }

    void oldFiguresNeverWarn() {
        Rig r;
        r.load({r.five(3, 7200, 1801)});
        r.load({r.five(3, 7200, 6 * 3600)});
        r.load({plan(u"Claude"_s, {window(u"5h"_s, 3, r.clock + 7200)}, 0)});
        QCOMPARE(r.server.got.size(), 0);
    }

    void nothingIsSentWhileLocked() {
        Rig r;
        r.srv.hold = true;
        r.m->pollController();
        QTRY_COMPARE_WITH_TIMEOUT(r.srv.held.size(), 1, 3000);
        r.m->setLocked(true);   // the answer arrives after the lock
        Controller::reply(r.srv.held.first(), 200, answer({r.five(3)}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.m->limitsRequestInFlight(), 3000);
        QTest::qWait(120);
        QCOMPARE(r.server.got.size(), 0);
        r.srv.hold = false;
        r.m->setLocked(false);
        r.load({r.five(3)});
        QCOMPARE(r.server.got.size(), 1);
    }

    void aRefusedWarningIsNotRemembered() {
        Rig r(false);   // no notification server yet
        r.load({r.five(3)});
        r.serve();
        r.load({r.five(3)});
        r.load({r.five(3)});
        QCOMPARE(r.server.got.size(), 1);
    }

    void switchingOffForgets() {
        Rig r;
        r.load({r.five(5, 600)});
        r.srv.body = "{\"on\":false,\"plans\":[]}";
        r.m->pollController();
        QTRY_COMPARE_WITH_TIMEOUT(r.m->limitsState(), u"off"_s, 3000);
        r.clock += 700;
        r.load({});
        QCOMPARE(r.server.got.size(), 1);
    }

    void theStateSaysWhyThereAreNoNumbers_data() {
        QTest::addColumn<int>("status");
        QTest::addColumn<QByteArray>("body");
        QTest::addColumn<QString>("state");
        QTest::newRow("plans") << 200 << answer({}) << u"ready"_s;
        QTest::newRow("off") << 200 << QByteArray("{\"on\":false,\"plans\":[]}") << u"off"_s;
        QTest::newRow("401") << 401 << QByteArray() << u"signedout"_s;
        QTest::newRow("403") << 403 << QByteArray() << u"forbidden"_s;
        QTest::newRow("404") << 404 << QByteArray() << u"missing"_s;
        QTest::newRow("500") << 500 << QByteArray() << u"error"_s;
        QTest::newRow("not JSON") << 200 << QByteArray("<html>") << u"error"_s;
    }
    void theStateSaysWhyThereAreNoNumbers() {
        QFETCH(int, status);
        QFETCH(QByteArray, body);
        QFETCH(QString, state);
        Rig r;
        r.srv.status = status;
        r.srv.body = body;
        r.m->pollController();
        QTRY_COMPARE_WITH_TIMEOUT(r.m->limitsState(), state, 3000);
    }

    void noControllerAndNoSession() {
        Rig r;
        r.srv.server.close();
        r.m->pollController();
        QTRY_COMPARE_WITH_TIMEOUT(r.m->limitsState(), u"unreachable"_s, 6000);
        QVERIFY(QFile::remove(r.dir.path() + u"/taos/session"_s));
        r.m->pollController();
        QCOMPARE(r.m->limitsState(), u"signedout"_s);
    }
};

QTEST_MAIN(DockAiLimitsWarnTest)
#include "test_dockailimitswarn.moc"
