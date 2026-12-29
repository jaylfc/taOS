// SPDX-License-Identifier: AGPL-3.0-or-later
// `taos-bar menu|status|prefs`: what an agent gets, through the command socket, on a private bus.
#include <QtTest>
#include <QJsonDocument>
#include <QJsonObject>
#include <memory>

#include "audio.h"
#include "baripc.h"
#include "barshell.h"
#include "bluezclient.h"
#include "fakeaudio.h"
#include "fakebus.h"
#include "lockwatch.h"
#include "menuhost.h"
#include "nmclient.h"

class TestBarCommand : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QTemporaryDir home;

private slots:
    void initTestCase() {
        QVERIFY(bus.start());
        // Before anything asks for the session bus or the config folder.
        qputenv("DBUS_SESSION_BUS_ADDRESS", bus.address().toUtf8());
        qputenv("XDG_CONFIG_HOME", home.path().toUtf8());
        qputenv("XDG_RUNTIME_DIR", home.path().toUtf8());
    }
    void commandsAreRefusedWhileLockedAndSettingsAreRead() {
        NmClient nm{QDBusConnection(QStringLiteral("none"))};
        BluezClient bt{QDBusConnection(QStringLiteral("none"))};
        FakeAudioBackend backend;
        Audio audio(&backend);
        MenuHost host(&nm, &bt, &audio);
        Taos::Pairing::LockWatch lock{QDBusConnection::sessionBus()};
        BarShell shell(&lock, &host);
        BarIpc ipc(&audio);
        QCOMPARE(ipc.run("menu list"), QStringLiteral("error: this session's bar has no menus"));
        ipc.setMenuCommands([&shell](const QStringList &w) { return shell.command(w); });
        // Nobody has said the desktop is unlocked.
        QCOMPARE(ipc.run("menu list"), QStringLiteral("error: the desktop is locked"));
        QCOMPARE(ipc.run("prefs set global-menu off"), QStringLiteral("error: the desktop is locked"));

        FakeTree screen(bus.connect(QStringLiteral("screen")));
        screen.methods["org.freedesktop.ScreenSaver.GetActive"] = [&screen](const QDBusMessage &m) {
            screen.send(m.createReply(false));
        };
        QVERIFY(screen.bus().registerService(QStringLiteral("org.freedesktop.ScreenSaver")));
        lock.start();
        QTRY_VERIFY(!lock.locked());

        QVERIFY(ipc.run("menu list").startsWith(QLatin1String("ok {")));
        QVERIFY(ipc.run("menu press 99 app.quit").startsWith(QLatin1String("error: that row is gone")));
        QCOMPARE(ipc.run("status list"), QStringLiteral("ok []"));
        QVERIFY(ipc.run("status press nobody m:1").startsWith(QLatin1String("error: no status icon")));
        QCOMPARE(ipc.run("prefs set global-menu off"), QStringLiteral("ok"));
        QCOMPARE(ipc.run("prefs set status-order b,a"), QStringLiteral("ok"));
        const QJsonObject prefs = QJsonDocument::fromJson(ipc.run("prefs").mid(3).toUtf8()).object();
        QCOMPARE(prefs.value("globalMenu").toBool(true), false);
        QCOMPARE(prefs.value("statusIcons").toBool(), true);
        QCOMPARE(prefs.value("foreignMenus").toBool(true), false);
        QCOMPARE(ipc.run("prefs set foreign-menus on"), QStringLiteral("ok"));
        QVERIFY(ipc.run("prefs").contains("\"foreignMenus\":true"));
        QVERIFY(QFile::exists(home.filePath("taos/bar.json")));
        QVERIFY(ipc.run("prefs set global-menu maybe").startsWith(QLatin1String("error: use")));
        QVERIFY(ipc.run("menu explode").startsWith(QLatin1String("error: use")));
    }
};

QTEST_MAIN(TestBarCommand)
#include "test_barcommand.moc"
