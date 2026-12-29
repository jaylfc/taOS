// SPDX-License-Identifier: AGPL-3.0-or-later
// The system menu's rows, apps, recent items, Updates dot and Force quit. Everything it does to the machine is
// faked (systemfake.h): no process is ended and nothing is run.
#include <QtTest>
#include <QFile>
#include <QLocalServer>
#include <QLocalSocket>
#include <QSignalSpy>
#include <sys/stat.h>
#include <unistd.h>

#include "systemfake.h"

namespace {
// The shapes native/update prints: check.py's answer and status.py's status().
QByteArray offer(int build) {
    return QStringLiteral("{\"state\": \"available\", \"message\": \"\", \"offer\": {\"commit\": \"%1\", \"build\": %2, "
                          "\"verified\": true, \"size\": 1048576, \"changes\": [{\"title\": \"A fix\", \"text\": \"\"}]}}")
        .arg(QString(40, QLatin1Char('a'))).arg(build).toUtf8();
}
const QByteArray kOffline = "{\"state\": \"offline\", \"message\": \"No connection.\", \"offer\": null}";
const QByteArray kUpToDate = "{\"state\": \"up-to-date\", \"message\": \"\", \"offer\": null}";
QByteArray installed(int build) {
    return QStringLiteral("{\"installed\": \"abcdef1\", \"build\": %1, \"previous\": null, \"can_go_back\": false, "
                          "\"note\": \"\", \"progress\": {\"phase\": \"idle\", \"step\": \"\", \"percent\": 0, "
                          "\"message\": \"\"}, \"history\": []}").arg(build).toUtf8();
}
const QString kCheck = QStringLiteral("taos-desktop-update check");
const QString kStatus = QStringLiteral("taos-desktop-update status");
const QString kList = QStringLiteral("taos-window list --json");
constexpr qint64 kHour = 60 * 60 * 1000;

bool stuck(const SystemMenu &m) {
    return m.runningWindows().value(0).toMap().value(QStringLiteral("stuck")).toBool();
}
}

class TestSystemMenu : public QObject {
    Q_OBJECT

private slots:
    void hidesRowsWhoseServicesAreMissing() {
        FakeSystem fake;
        SystemMenu menu(fake.deps());
        menu.refresh();
        QVERIFY(!menu.hasAbout() && !menu.hasSettings() && !menu.hasUpdates() && !menu.hasStore());
        QVERIFY(!menu.hasForceQuit() && !menu.canLock() && !menu.canSignOut());
        QVERIFY(!menu.canSleep() && !menu.canRestart() && !menu.canShutdown());
        QVERIFY(menu.recentItems().isEmpty());
        QVERIFY(!menu.updateAvailable());
    }

    void opensTheAppsAndSaysWhenOneCannotStart() {
        FakeSystem fake;
        fake.present = {QStringLiteral("taos-settings"), QStringLiteral("taos-store")};
        SystemMenu menu(fake.deps());
        menu.refresh();
        QSignalSpy done(&menu, &SystemMenu::done);
        menu.openAbout();
        menu.openSettings();
        menu.openUpdates();
        menu.openStore();
        QCOMPARE(done.size(), 4);
        QCOMPARE(fake.launched[0].second, QStringList({QStringLiteral("--section"), QStringLiteral("about")}));
        QVERIFY(fake.launched[1].second.isEmpty());
        QCOMPARE(fake.launched[2].second, QStringList({QStringLiteral("--section"), QStringLiteral("updates")}));
        QCOMPARE(fake.launched[3].first, QStringLiteral("taos-store"));
        fake.launchOk = false;
        menu.openStore();
        QCOMPARE(done.size(), 4);
        QVERIFY(!menu.errorText().isEmpty());
    }

    void updateDotComesFromCheckAndIsAskedEveryFewHours() {
        FakeSystem fake;
        fake.present = {QStringLiteral("taos-settings"), QStringLiteral("taos-desktop-update")};
        fake.outputs[kCheck] = {0, offer(12)};
        fake.outputs[kStatus] = {0, installed(11)};
        SystemMenu menu(fake.deps());
        menu.refresh();
        QVERIFY(menu.updateAvailable());
        menu.refresh();
        menu.refresh();
        fake.clock += kHour;
        menu.refresh();
        QCOMPARE(fake.count(kCheck), 1);  // never at each menu open
        QVERIFY(menu.updateAvailable());

        SystemMenu restarted(fake.deps());  // the answer is kept across a restart of the bar
        restarted.refresh();
        QCOMPARE(fake.count(kCheck), 1);
        QVERIFY(restarted.updateAvailable());

        fake.clock += 5 * kHour;
        fake.outputs[kCheck] = {0, kOffline};
        menu.refresh();
        QCOMPARE(fake.count(kCheck), 2);
        QVERIFY(menu.updateAvailable());  // offline says nothing new

        fake.clock += 5 * kHour;
        fake.outputs[kCheck] = {0, kUpToDate};
        menu.refresh();
        QVERIFY(!menu.updateAvailable());
    }

    void updateDotGoesWhenTheOfferIsInstalledAndTheUpdaterIsFoundOutsideThePath() {
        FakeSystem fake;
        const QString updater = QStringLiteral("/usr/lib/taos/update/taos-desktop-update");
        fake.present = {QStringLiteral("taos-settings"), updater};
        fake.outputs[updater + QStringLiteral(" check")] = {0, offer(12)};
        fake.outputs[updater + QStringLiteral(" status")] = {0, installed(11)};
        SystemMenu menu(fake.deps());
        menu.refresh();
        QVERIFY(menu.updateAvailable());
        fake.outputs[updater + QStringLiteral(" status")] = {0, installed(12)};
        menu.refresh();
        QVERIFY(!menu.updateAvailable());
    }

    void quitAsksFirstAndOnlyAHungWindowCanBeForced() {
        FakeSystem fake;
        fake.openWindow(3, kFakePid, QStringLiteral("Draft"));
        SystemMenu menu(fake.deps());
        menu.refresh();
        menu.refreshWindows();
        QCOMPARE(fake.count(kList), 1);
        menu.quitWindow(3);
        QCOMPARE(fake.count(QStringLiteral("taos-window close 3")), 1);
        QCOMPARE(fake.count(kList), 1);  // the list is read after the close, not at once
        QVERIFY(!stuck(menu));
        menu.quitWindow(3);  // too early: still being asked
        QVERIFY(fake.killed.isEmpty());
        QTRY_VERIFY(stuck(menu));
        QVERIFY(fake.killed.isEmpty());
        menu.quitWindow(3);
        QCOMPARE(fake.killed, QList<qint64>{kFakePid});
    }

    void aWindowThatClosesIsNeverForced() {
        FakeSystem fake;
        fake.openWindow(3, kFakePid, QStringLiteral("Draft"));
        SystemMenu menu(fake.deps());
        menu.refresh();
        menu.refreshWindows();
        menu.quitWindow(3);
        fake.noWindows();
        QTRY_VERIFY(menu.runningWindows().isEmpty());
        QTest::qWait(150);
        QVERIFY(fake.killed.isEmpty());
    }

    void reopeningTheMenuStartsAgainWithQuit() {
        FakeSystem fake;
        fake.openWindow(3, kFakePid, QStringLiteral("Draft"));
        SystemMenu menu(fake.deps());
        menu.refresh();
        menu.refreshWindows();
        menu.quitWindow(3);
        QTRY_VERIFY(stuck(menu));
        menu.refresh();  // the menu is opened again, perhaps much later
        menu.refreshWindows();
        QVERIFY(!stuck(menu));
        menu.quitWindow(3);
        QVERIFY(fake.killed.isEmpty());
        QCOMPARE(fake.count(QStringLiteral("taos-window close 3")), 2);
    }

    void forceQuitRefuses_data() {
        QTest::addColumn<qint64>("pid");
        QTest::addColumn<quint64>("startAfter");
        QTest::addColumn<qint64>("uid");
        QTest::addColumn<QString>("name");
        QTest::newRow("pid reused") << kFakePid << quint64(9999) << qint64(1000) << "editor";
        QTest::newRow("another person") << kFakePid << quint64(4242) << qint64(0) << "editor";
        QTest::newRow("pid one") << qint64(1) << quint64(4242) << qint64(1000) << "editor";
        QTest::newRow("this bar") << kFakePid + 999 << quint64(4242) << qint64(1000) << "editor";
        QTest::newRow("the dock") << kFakePid << quint64(4242) << qint64(1000) << "taos-dock";
        QTest::newRow("comm cut short") << kFakePid << quint64(4242) << qint64(1000) << "taos-shell-sess";
        QTest::newRow("compositor") << kFakePid << quint64(4242) << qint64(1000) << "kwin_wayland";
    }
    void forceQuitRefuses() {
        QFETCH(qint64, pid);
        QFETCH(quint64, startAfter);
        QFETCH(qint64, uid);
        QFETCH(QString, name);
        FakeSystem fake;
        fake.openWindow(3, pid, QStringLiteral("Draft"), name);
        SystemMenu menu(fake.deps());
        menu.refresh();
        menu.refreshWindows();
        menu.quitWindow(3);
        QTRY_VERIFY(stuck(menu));
        fake.processes[pid] = FakeSystem::process(startAfter, uid, name);
        menu.quitWindow(3);
        QVERIFY(fake.killed.isEmpty());
        QVERIFY(!menu.errorText().isEmpty());
    }

    void readsAProcessStartTimeAndOwner() {
        const ProcessInfo me = SystemIo::readProcess(::getpid());  // reading only
        QVERIFY(me.exists);
        QVERIFY(me.startTime > 0);
        QCOMPARE(me.uid, qint64(::getuid()));
        QVERIFY(me.names.contains(QStringLiteral("test_systemmenu")));
        QVERIFY(!SystemIo::readProcess(kFakePid).exists);
    }

    void recentItemsReadAndClearInOneStep() {
        FakeSystem fake;
        const QString xbel = fake.deps().recentXbelPath;
        QFile f(xbel);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<xbel version=\"1.1\">\n"
                "<bookmark href=\"file:///home/taos/report.pdf\" modified=\"2026-12-28T11:00:00Z\"/>\n"
                "<bookmark href=\"file:///home/taos/notes.md\" modified=\"2026-12-28T12:00:00Z\">"
                "<title>notes.md</title></bookmark>\n</xbel>");
        f.close();
        fake.present = {QStringLiteral("xdg-open")};
        SystemMenu menu(fake.deps());
        menu.refresh();
        QCOMPARE(menu.recentItems().size(), 2);
        QCOMPARE(menu.recentItems().first().toMap().value(QStringLiteral("title")).toString(), QStringLiteral("notes.md"));
        menu.openRecent(menu.recentItems().first().toMap().value(QStringLiteral("target")).toString());
        QCOMPARE(fake.launched.value(0).first, QStringLiteral("xdg-open"));

        struct ::stat before {}, after {};
        QCOMPARE(::stat(QFile::encodeName(xbel).constData(), &before), 0);
        QFile reader(xbel);  // another app that has the old list open keeps a whole file
        QVERIFY(reader.open(QIODevice::ReadOnly));
        menu.clearRecent();
        QVERIFY(menu.recentItems().isEmpty());
        QCOMPARE(::stat(QFile::encodeName(xbel).constData(), &after), 0);
        QVERIFY(before.st_ino != after.st_ino);
        QVERIFY(reader.readAll().contains("notes.md"));
    }

    void dateAndTimeOpensDockHomePanelViaSocket() {
        FakeSystem fake;
        QLocalServer srv;
        QVERIFY(srv.listen(fake.deps().dockSocketPath));
        QByteArray received;
        connect(&srv, &QLocalServer::newConnection, &srv, [&] {
            QLocalSocket *c = srv.nextPendingConnection();
            c->waitForReadyRead(1000);
            received = c->readAll();
            c->write("ok\n");
            c->flush();
            c->disconnectFromServer();
        });
        SystemMenu menu(fake.deps());
        menu.refresh();
        QVERIFY(menu.canOpenHomePanel());
        QVERIFY(menu.openHomePanel(QStringLiteral("DP-1")));
        QTRY_VERIFY(received.contains("activate system:status"));
    }
};

QTEST_MAIN(TestSystemMenu)
#include "test_systemmenu.moc"
