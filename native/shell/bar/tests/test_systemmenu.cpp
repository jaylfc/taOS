// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QDir>
#include <QFile>
#include <QLocalServer>
#include <QLocalSocket>
#include <QSet>
#include <QTemporaryDir>

#include "systemmenu.h"

struct Spy {
    QSet<QString> present;
    QList<QPair<QString, QStringList>> launched;
    QHash<QString, QPair<int, QByteArray>> cmdOutputs;
    QStringList powerCalls;
    bool lockCalled = false;
    bool logoutCalled = false;
    bool screenSaverPresent = false;
    bool kwinShutdownPresent = false;
    bool login1CanSuspend = false;
    bool login1CanReboot = false;
    bool login1CanPowerOff = false;

    SystemMenu::Deps deps(const QString &recentPath, const QString &dockSock) {
        SystemMenu::Deps d;
        d.programExists = [this](const QString &name) { return present.contains(name); };
        d.launch = [this](const QString &prog, const QStringList &args) {
            launched.append({prog, args});
            return true;
        };
        d.runCommand = [this](const QString &prog, const QStringList &args,
                              std::function<void(int, const QByteArray &)> done) {
            const QString key = prog + QLatin1Char(' ') + args.join(QLatin1Char(' '));
            if (cmdOutputs.contains(key)) {
                const auto res = cmdOutputs.value(key);
                done(res.first, res.second);
            } else {
                done(-1, {});
            }
        };
        d.probeServices = [this](SystemMenu::ServiceCaps *caps) {
            caps->screenSaver = screenSaverPresent;
            caps->kwinShutdown = kwinShutdownPresent;
            caps->login1Suspend = login1CanSuspend;
            caps->login1Reboot = login1CanReboot;
            caps->login1PowerOff = login1CanPowerOff;
        };
        d.powerCall = [this](const QString &method) {
            powerCalls << method;
            return true;
        };
        d.lockCall = [this]() {
            lockCalled = true;
            return true;
        };
        d.logoutCall = [this]() {
            logoutCalled = true;
            return true;
        };
        d.recentXbelPath = recentPath;
        d.dockSocketPath = dockSock;
        return d;
    }
};

class TestSystemMenu : public QObject {
    Q_OBJECT

private slots:
    void hidesRowsWhoseServicesAreMissing() {
        QTemporaryDir tmp;
        Spy spy;
        SystemMenu menu(spy.deps(tmp.filePath(QStringLiteral("recently-used.xbel")),
                                 tmp.filePath(QStringLiteral("dock.sock"))));
        menu.refresh();
        QVERIFY(!menu.hasAbout());
        QVERIFY(!menu.hasSettings());
        QVERIFY(!menu.hasUpdates());
        QVERIFY(!menu.hasStore());
        QVERIFY(!menu.hasForceQuit());
        QVERIFY(!menu.canSleep());
        QVERIFY(!menu.canRestart());
        QVERIFY(!menu.canShutdown());
        QVERIFY(!menu.canLock());
        QVERIFY(!menu.canSignOut());
        QVERIFY(menu.recentItems().isEmpty());
        QCOMPARE(menu.updateCount(), 0);
        QVERIFY(menu.updateBadge().isEmpty());
    }

    void launchesAppsAndShowsUpdateBadge() {
        QTemporaryDir tmp;
        Spy spy;
        spy.present = {QStringLiteral("taos-settings"), QStringLiteral("taos-store"),
                       QStringLiteral("taos-desktop-update")};
        spy.cmdOutputs.insert(
            QStringLiteral("taos-desktop-update status"),
            {0, QByteArray("{\"available\":true,\"updates_count\":2,\"available_version\":\"1.2.0\"}")});

        SystemMenu menu(spy.deps(tmp.filePath(QStringLiteral("recently-used.xbel")),
                                 tmp.filePath(QStringLiteral("dock.sock"))));
        menu.refresh();

        QVERIFY(menu.hasAbout());
        QVERIFY(menu.hasSettings());
        QVERIFY(menu.hasUpdates());
        QVERIFY(menu.hasStore());
        QCOMPARE(menu.updateCount(), 2);
        QCOMPARE(menu.updateBadge(), QStringLiteral("2"));

        menu.openAbout();
        menu.openSettings();
        menu.openUpdates();
        menu.openStore();
        QCOMPARE(spy.launched.size(), 4);
        QCOMPARE(spy.launched[0].first, QStringLiteral("taos-settings"));
        QCOMPARE(spy.launched[0].second, QStringList({QStringLiteral("--section"), QStringLiteral("about")}));
        QCOMPARE(spy.launched[1].first, QStringLiteral("taos-settings"));
        QVERIFY(spy.launched[1].second.isEmpty());
        QCOMPARE(spy.launched[2].first, QStringLiteral("taos-settings"));
        QCOMPARE(spy.launched[2].second, QStringList({QStringLiteral("--section"), QStringLiteral("updates")}));
        QCOMPARE(spy.launched[3].first, QStringLiteral("taos-store"));
    }

    void recentItemsReadAndClear() {
        QTemporaryDir tmp;
        const QString xbel = tmp.filePath(QStringLiteral("recently-used.xbel"));
        QFile f(xbel);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
                "<xbel version=\"1.1\">\n"
                "  <bookmark href=\"file:///home/taos/notes.md\" added=\"2026-12-28T10:00:00Z\" modified=\"2026-12-28T12:00:00Z\" visited=\"2026-12-28T12:00:00Z\">\n"
                "    <title>notes.md</title>\n"
                "  </bookmark>\n"
                "  <bookmark href=\"file:///home/taos/report.pdf\" added=\"2026-12-28T09:00:00Z\" modified=\"2026-12-28T11:00:00Z\" visited=\"2026-12-28T11:00:00Z\"/>\n"
                "</xbel>");
        f.close();

        Spy spy;
        spy.present = {QStringLiteral("xdg-open")};
        SystemMenu menu(spy.deps(xbel, tmp.filePath(QStringLiteral("dock.sock"))));
        menu.refresh();

        QCOMPARE(menu.recentItems().size(), 2);
        QCOMPARE(menu.recentItems().first().toMap().value(QStringLiteral("title")).toString(),
                 QStringLiteral("notes.md"));

        menu.openRecent(menu.recentItems().first().toMap().value(QStringLiteral("target")).toString());
        QCOMPARE(spy.launched.size(), 1);
        QCOMPARE(spy.launched[0].first, QStringLiteral("xdg-open"));

        menu.clearRecent();
        QVERIFY(menu.recentItems().isEmpty());
    }

    void destructivePowerAndSessionActionsAskFirst() {
        QTemporaryDir tmp;
        Spy spy;
        spy.login1CanSuspend = true;
        spy.login1CanReboot = true;
        spy.login1CanPowerOff = true;
        spy.screenSaverPresent = true;
        spy.kwinShutdownPresent = true;

        SystemMenu menu(spy.deps(tmp.filePath(QStringLiteral("recently-used.xbel")),
                                 tmp.filePath(QStringLiteral("dock.sock"))));
        menu.refresh();

        QVERIFY(menu.canSleep());
        QVERIFY(menu.canRestart());
        QVERIFY(menu.canShutdown());
        QVERIFY(menu.canLock());
        QVERIFY(menu.canSignOut());

        // First request arms, never runs immediately.
        menu.requestConfirm(QStringLiteral("restart"));
        QCOMPARE(menu.armedAction(), QStringLiteral("restart"));
        QVERIFY(spy.powerCalls.isEmpty());

        menu.cancelConfirm();
        QVERIFY(menu.armedAction().isEmpty());
        QVERIFY(spy.powerCalls.isEmpty());

        menu.requestConfirm(QStringLiteral("restart"));
        menu.confirmAction(QStringLiteral("restart"));
        QCOMPARE(spy.powerCalls, QStringList({QStringLiteral("Reboot")}));
        QVERIFY(menu.armedAction().isEmpty());

        menu.requestConfirm(QStringLiteral("shutdown"));
        QCOMPARE(menu.armedAction(), QStringLiteral("shutdown"));
        menu.confirmAction(QStringLiteral("shutdown"));
        QCOMPARE(spy.powerCalls, QStringList({QStringLiteral("Reboot"), QStringLiteral("PowerOff")}));

        menu.requestConfirm(QStringLiteral("signout"));
        QCOMPARE(menu.armedAction(), QStringLiteral("signout"));
        QVERIFY(!spy.logoutCalled);
        menu.confirmAction(QStringLiteral("signout"));
        QVERIFY(spy.logoutCalled);

        // Sleep and Lock execute directly.
        menu.sleep();
        QCOMPARE(spy.powerCalls.last(), QStringLiteral("Suspend"));
        menu.lockScreen();
        QVERIFY(spy.lockCalled);
    }

    void dateAndTimeOpensDockHomePanelViaSocket() {
        QTemporaryDir tmp;
        const QString sockPath = tmp.filePath(QStringLiteral("dock.sock"));
        QLocalServer srv;
        QVERIFY(srv.listen(sockPath));
        QByteArray received;
        connect(&srv, &QLocalServer::newConnection, &srv, [&] {
            QLocalSocket *c = srv.nextPendingConnection();
            c->waitForReadyRead(1000);
            received = c->readAll();
            c->write("ok\n");
            c->flush();
            c->disconnectFromServer();
        });

        Spy spy;
        SystemMenu menu(spy.deps(tmp.filePath(QStringLiteral("recently-used.xbel")), sockPath));
        menu.refresh();
        QVERIFY(menu.canOpenHomePanel());
        QVERIFY(menu.openHomePanel(QStringLiteral("DP-1")));
        QTRY_VERIFY(received.contains("activate system:status"));
    }
};

QTEST_MAIN(TestSystemMenu)
#include "test_systemmenu.moc"
