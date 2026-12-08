// SPDX-License-Identifier: AGPL-3.0-or-later
// tsk-6q742s: the bar's idle indicator model. A fake feed pushes the daemon's report;
// the model shows the coffee cup only while something keeps the screen awake.
#include <QtTest>
#include "idle.h"

class FakeFeed : public IdleFeed {
public:
    QVariantMap rep;
    bool up = false;
    QVariantMap status(bool *ok) override { if (ok) *ok = up; return rep; }
    void refresh() override { emit statusChanged(); }
    void push(const QVariantMap &m) { rep = m; up = true; emit statusChanged(); }
    void down() { up = false; emit availableChanged(); emit statusChanged(); }
};

static QVariantMap report(bool staysOn, const QString &summary, int nBlockers)
{
    QVariantList bl;
    for (int i = 0; i < nBlockers; ++i)
        bl.append(QVariantMap{{QStringLiteral("id"), QStringLiteral("w%1").arg(i)},
                              {QStringLiteral("appId"), QStringLiteral("Chromium")},
                              {QStringLiteral("kind"), QStringLiteral("wayland-inhibitor")}});
    return QVariantMap{{QStringLiteral("screenStaysOn"), staysOn},
                      {QStringLiteral("summary"), summary},
                      {QStringLiteral("idle"), false},
                      {QStringLiteral("blockers"), bl}};
}

class TestIdle : public QObject {
    Q_OBJECT
private slots:
    void hiddenWithoutTheDaemon() {
        FakeFeed feed;
        Idle idle(&feed);
        QVERIFY(!idle.available());
        QVERIFY(!idle.screenStaysOn());
        QVERIFY(idle.description().isEmpty());
    }
    void cupOnlyWhileSomethingBlocks() {
        FakeFeed feed;
        Idle idle(&feed);
        feed.push(report(false, QStringLiteral("Screen can sleep."), 0));
        QVERIFY(idle.available());
        QVERIFY(!idle.screenStaysOn());
        QVERIFY(idle.description().isEmpty());
        feed.push(report(true, QStringLiteral("Screen stays on: kept awake by Chromium (Internet apps) playing video"), 1));
        QVERIFY(idle.screenStaysOn());
        QCOMPARE(idle.blockerCount(), 1);
        QVERIFY(idle.description().contains(QStringLiteral("Chromium")));
    }
    void daemonGoingAwayHidesTheCup() {
        FakeFeed feed;
        Idle idle(&feed);
        feed.push(report(true, QStringLiteral("Screen stays on: kept awake by Chromium"), 1));
        QVERIFY(idle.screenStaysOn());
        feed.down();
        QVERIFY(!idle.available());
        QVERIFY(!idle.screenStaysOn());
        QVERIFY(idle.description().isEmpty());
    }
};

QTEST_MAIN(TestIdle)
#include "test_idle.moc"