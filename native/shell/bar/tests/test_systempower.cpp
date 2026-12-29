// SPDX-License-Identifier: AGPL-3.0-or-later
// Sleep, restart, shut down, lock and sign out, with fakes for every command and for login1. The last test
// talks to a fake login1 on a private bus. Nothing here touches the real system or session bus.
#include <QtTest>
#include <QSignalSpy>

#include "fakebus.h"
#include "systemfake.h"

namespace {
const QString kRefused = QStringLiteral("org.freedesktop.DBus.Error.AccessDenied");
const QString kNoReply = QStringLiteral("org.freedesktop.DBus.Error.NoReply");
const QString kKwin = QStringLiteral("taos-kwin-session logout");

void allYes(FakeSystem &fake) {
    for (const char *m : {"CanSuspend", "CanReboot", "CanPowerOff"})
        fake.login1[QString::fromLatin1(m)] = FakeSystem::says(QStringLiteral("yes"));
}
void signOut(SystemMenu &menu) {
    menu.refresh();
    menu.requestConfirm(QStringLiteral("signout"));
    menu.confirmAction(QStringLiteral("signout"));
}
}

class TestSystemPower : public QObject {
    Q_OBJECT

private slots:
    void signOutUsesOurSessionScriptFirst() {
        FakeSystem fake;
        fake.present = {QStringLiteral("taos-kwin-session"), QStringLiteral("loginctl"), QStringLiteral("swaymsg")};
        fake.sessionNames = {QStringLiteral("org.kde.Shutdown")};
        fake.outputs[kKwin] = {0, {}};
        SystemMenu menu(fake.deps());
        QSignalSpy done(&menu, &SystemMenu::done);
        signOut(menu);
        QCOMPARE(fake.commands, QStringList{kKwin});
        QVERIFY(fake.sessionCalls.isEmpty());
        QCOMPARE(done.size(), 1);
    }

    void signOutGoesOnWhenTheScriptFailsAndDoesNotWait() {
        FakeSystem fake;
        fake.present = {QStringLiteral("taos-kwin-session"), QStringLiteral("loginctl")};
        fake.outputs[kKwin] = {1, {}};
        fake.outputs[QStringLiteral("loginctl terminate-session 7")] = {0, {}};
        fake.slow = {kKwin};
        SystemMenu menu(fake.deps());
        QSignalSpy done(&menu, &SystemMenu::done);
        signOut(menu);  // returns while the script is still running
        QCOMPARE(fake.commands, QStringList{kKwin});
        QCOMPARE(done.size(), 0);
        fake.held.take(kKwin)();
        QCOMPARE(fake.commands, QStringList({kKwin, QStringLiteral("loginctl terminate-session 7")}));
        QCOMPARE(done.size(), 1);
    }

    void theAccountSignOutNeverHoldsUpTheSession_data() {
        QTest::addColumn<bool>("answers");
        QTest::newRow("it fails") << true;
        QTest::newRow("it hangs") << false;
    }
    void theAccountSignOutNeverHoldsUpTheSession() {
        QFETCH(bool, answers);
        const QString account = QStringLiteral("taos-session logout");
        FakeSystem fake;
        fake.present = {QStringLiteral("taos-session"), QStringLiteral("taos-kwin-session")};
        fake.outputs[kKwin] = {0, {}};
        if (!answers) fake.slow = {account};
        SystemMenu menu(fake.deps());
        QSignalSpy done(&menu, &SystemMenu::done);
        signOut(menu);
        QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 2000);
        QCOMPARE(fake.commands, QStringList({account, kKwin}));
        if (!answers) fake.held.take(account)();  // a late answer changes nothing
        QCOMPARE(fake.commands.size(), 2);
    }

    void signOutThatCannotBeDoneIsSaid() {
        FakeSystem fake;
        fake.present = {QStringLiteral("taos-kwin-session")};
        fake.outputs[kKwin] = {1, {}};
        SystemMenu menu(fake.deps());
        QSignalSpy done(&menu, &SystemMenu::done);
        signOut(menu);
        QCOMPARE(done.size(), 0);
        QCOMPARE(menu.errorText(), QStringLiteral("Could not sign out."));
    }

    void rowsFollowWhatLogin1Says_data() {
        QTest::addColumn<QString>("answer");
        QTest::addColumn<bool>("shown");
        QTest::newRow("yes") << "yes" << true;
        QTest::newRow("challenge") << "challenge" << true;
        QTest::newRow("no") << "no" << false;
        QTest::newRow("na") << "na" << false;
        QTest::newRow("not there, systemctl") << "" << true;
    }
    void rowsFollowWhatLogin1Says() {
        QFETCH(QString, answer);
        QFETCH(bool, shown);
        FakeSystem fake;
        fake.present = {QStringLiteral("systemctl")};
        if (!answer.isEmpty())
            for (const char *m : {"CanSuspend", "CanReboot", "CanPowerOff"})
                fake.login1[QString::fromLatin1(m)] = FakeSystem::says(answer);
        SystemMenu menu(fake.deps());
        menu.refresh();
        QCOMPARE(menu.canSleep(), shown);
        QCOMPARE(menu.canRestart(), shown);
        QCOMPARE(menu.canShutdown(), shown);
    }

    void systemctlIsOnlyForWhenLogin1IsNotThere_data() {
        QTest::addColumn<bool>("there");
        QTest::addColumn<QString>("error");
        QTest::addColumn<int>("runs");
        QTest::newRow("refused") << true << kRefused << 0;
        QTest::newRow("timed out") << true << kNoReply << 0;
        QTest::newRow("not there") << false << QString() << 1;
    }
    void systemctlIsOnlyForWhenLogin1IsNotThere() {
        QFETCH(bool, there);
        QFETCH(QString, error);
        QFETCH(int, runs);
        FakeSystem fake;
        fake.present = {QStringLiteral("systemctl")};
        allYes(fake);
        fake.outputs[QStringLiteral("systemctl reboot")] = {0, {}};
        SystemMenu menu(fake.deps());
        menu.refresh();
        if (there) fake.login1[QStringLiteral("Reboot")] = FakeSystem::errs(error);
        QSignalSpy done(&menu, &SystemMenu::done);
        menu.requestConfirm(QStringLiteral("restart"));
        menu.confirmAction(QStringLiteral("restart"));
        QCOMPARE(fake.count(QStringLiteral("systemctl reboot")), runs);
        QCOMPARE(done.size(), runs);
        QCOMPARE(menu.errorText().isEmpty(), runs == 1);
    }

    void confirmingWaitsForThePerson() {
        FakeSystem fake;
        allYes(fake);
        fake.login1[QStringLiteral("PowerOff")] = FakeSystem::says({});
        SystemMenu menu(fake.deps());
        menu.refresh();
        menu.requestConfirm(QStringLiteral("shutdown"));
        QTest::qWait(5200);  // no clock takes the question away
        QCOMPARE(menu.armedAction(), QStringLiteral("shutdown"));
        QVERIFY(!fake.login1Calls.contains(QStringLiteral("PowerOff")));
        menu.confirmAction(QStringLiteral("shutdown"));
        QCOMPARE(fake.login1Calls.last(), QStringLiteral("PowerOff"));
    }

    void sleepAndLockSayWhatDidNotWork() {
        FakeSystem fake;
        allYes(fake);
        fake.login1[QStringLiteral("Suspend")] = FakeSystem::errs(kRefused);
        fake.sessionNames = {QStringLiteral("org.freedesktop.ScreenSaver")};
        fake.sessionOk = false;
        SystemMenu menu(fake.deps());
        menu.refresh();
        QSignalSpy done(&menu, &SystemMenu::done);
        menu.sleep();
        QCOMPARE(menu.errorText(), QStringLiteral("Could not put the computer to sleep. The system refused."));
        menu.lockScreen();
        QCOMPARE(menu.errorText(), QStringLiteral("Could not lock the screen."));
        QCOMPARE(done.size(), 0);
        fake.sessionOk = true;
        menu.lockScreen();
        QCOMPARE(done.size(), 1);
    }

    void login1OnAPrivateBus() {
        PrivateBus bus;
        QVERIFY(bus.start());
        const QDBusConnection client = bus.connect(QStringLiteral("power-client"));
        const auto ask = [&](const QString &method, int timeoutMs) {
            Login1Reply got;
            bool answered = false;
            SystemIo::askLogin1(client, method, {true}, timeoutMs, this, [&](const Login1Reply &r) {
                got = r;
                answered = true;
            });
            [&] { QTRY_VERIFY_WITH_TIMEOUT(answered, 5000); }();
            return got;
        };
        QVERIFY(!ask(QStringLiteral("Reboot"), 2000).reachable);  // nobody has the name

        QDBusConnection serverConn = bus.connect(QStringLiteral("power-login1"));
        FakeTree login1(serverConn);
        QVERIFY(serverConn.registerService(QStringLiteral("org.freedesktop.login1")));
        login1.methods[QStringLiteral("org.freedesktop.login1.Manager.Reboot")] = [&](const QDBusMessage &m) {
            serverConn.send(m.createErrorReply(kRefused, QStringLiteral("no")));
        };
        login1.methods[QStringLiteral("org.freedesktop.login1.Manager.Suspend")] = [](const QDBusMessage &) {};
        const Login1Reply refused = ask(QStringLiteral("Reboot"), 2000);
        QVERIFY(refused.reachable && !refused.ok);
        const Login1Reply silent = ask(QStringLiteral("Suspend"), 300);
        QVERIFY(silent.reachable && !silent.ok);
    }
};

QTEST_GUILESS_MAIN(TestSystemPower)
#include "test_systempower.moc"
