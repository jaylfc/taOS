// SPDX-License-Identifier: AGPL-3.0-or-later
// The focused window's name and menus in the bar, over a fake window bridge and fake apps on a private bus.
#include <QtTest>
#include <QJsonDocument>
#include <QDBusConnectionInterface>
#include <QKeyEvent>
#include <QSignalSpy>
#include <QStandardPaths>

#include "appmenu_rig.h"
#include "menuexporter.h"

class TestAppMenu : public QObject {
    Q_OBJECT
    std::unique_ptr<Rig> r;

private slots:
    void initTestCase() {
        QStandardPaths::setTestModeEnabled(true);
        const QString dir = QStandardPaths::writableLocation(QStandardPaths::ApplicationsLocation);
        QVERIFY(QDir().mkpath(dir));
        QFile f(dir + QStringLiteral("/org.example.Writer.desktop"));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("[Desktop Entry]\nName=Writer\nExec=true\n");
    }
    void init() {
        r = std::make_unique<Rig>();
        QVERIFY(r->start());
    }
    void cleanup() { r.reset(); }

    void nameFollowsFocus() {
        r->show({win("a", "org.example.Writer", 11, true)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Writer"));
        r->show({win("b", "org.example.paint", 12, true)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Paint"));
    }
    void desktopHasItsOwnName() {
        r->show({win("a", "org.example.Writer", 11, false)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Desktop"));
    }
    void lockedUnknownAndPrivateShowNothing() {
        r->show({win("a", "org.example.Writer", 11, true)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Writer"));
        r->locked = true;
        r->menu->update();
        QCOMPARE(r->menu->appName(), QString());
        r->locked = false;
        r->menu->update();
        QCOMPARE(r->menu->appName(), QStringLiteral("Writer"));
        QVariantMap secret = win("a", "org.example.Writer", 11, true);
        secret.insert(QStringLiteral("private"), true);
        r->show({secret});
        QTRY_COMPARE(r->menu->appName(), QString());
        // The bridge's mark for a window that asks not to be captured.
        r->show({win("a", "org.example.Writer", 11, true)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Writer"));
        secret = win("a", "org.example.Writer", 11, true);
        secret.insert(QStringLiteral("no_capture"), true);
        r->show({secret});
        QTRY_COMPARE(r->menu->appName(), QString());
    }
    void pairingNeverGuesses() {
        QList<MenuRegistration> regs{{":1.1", "/a", 5, 1, 1000, {}}};
        // one menu, one window that appeared with it: at once
        QVERIFY(menupairing::pair(&regs, {{"w", 5, 1001}}, 1001));
        QCOMPARE(regs.at(0).uuid, QStringLiteral("w"));
        // a window that was there before the menu: wait for the one the menu may belong to
        regs = {{":1.1", "/a", 5, 1, 9000, {}}};
        QVERIFY(!menupairing::pair(&regs, {{"old", 5, 0}}, 9000));
        QVERIFY(menupairing::pair(&regs, {{"old", 5, 0}, {"new", 5, 9050}}, 9500));
        QCOMPARE(regs.at(0).uuid, QStringLiteral("new"));
        // two menus and two windows at the same moment: no telling, so neither gets one
        regs = {{":1.1", "/a", 5, 1, 100, {}}, {":1.1", "/b", 5, 2, 100, {}}};
        QVERIFY(!menupairing::pair(&regs, {{"x", 5, 110}, {"y", 5, 110}}, 5000));
        // never across processes
        regs = {{":1.1", "/a", 5, 1, 100, {}}};
        QVERIFY(!menupairing::pair(&regs, {{"z", 6, 110}}, 5000));
    }
    void registrarMapsWindowToMenu() {
        auto app = r->app({"_File", "_Edit"});
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File", "Edit"}));
        QCOMPARE(r->menu->rows(0).value(0).toMap().value("text").toString(), QStringLiteral("File one"));
    }
    void focusChangeSwapsTheMenusAndAPressReachesOneApp() {
        const qint64 pid = QCoreApplication::applicationPid();
        auto first = r->app({"File"});
        r->show({win("a", "org.example.Writer", pid, true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
        const int old = r->menu->serial();
        auto second = r->app({"Image"}, 8);
        r->show({win("a", "org.example.Writer", pid, false), win("b", "org.example.paint", pid, true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"Image"}));
        QCOMPARE(r->menu->appName(), QStringLiteral("Paint"));
        QVERIFY(!r->menu->press(old, "m:101"));  // drawn for the other window
        QVERIFY(r->menu->press(r->menu->serial(), "m:101"));
        QTRY_COMPARE(second->eventCount(), 1);
        QTest::qWait(100);
        QCOMPARE(second->eventCount(), 1);
        QCOMPARE(first->eventCount(), 0);
        QVERIFY(r->verbs.contains(QStringList({"focus", "b"})));
    }
    void lateAnswerOfTheOldWindowChangesNothing() {
        const qint64 pid = QCoreApplication::applicationPid();
        auto slow = r->app({"Old"});
        QList<QDBusMessage> held;
        slow->methods["com.canonical.dbusmenu.GetLayout"] = [&held](const QDBusMessage &m) { held << m; };
        r->show({win("a", "org.example.Writer", pid, true)});
        QTRY_VERIFY(!held.isEmpty());
        r->show({win("a", "org.example.Writer", pid, false), win("b", "org.example.paint", pid, true)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Paint"));
        MenuLayoutItem stale;
        stale.children << MenuLayoutItem{1, {{"label", "Old"}}, {}};
        slow->reply(held.first(), {uint(9), QVariant::fromValue(stale)});
        QTest::qWait(200);
        QCOMPARE(r->menu->titles(), QStringList());
    }
    void anAppWithoutAMenuGetsHideAndQuit() {
        r->show({win("a", "org.example.Writer", 4242, true)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Writer"));
        QCOMPARE(r->menu->titles(), QStringList());
        QStringList texts;
        for (const QVariant &v : r->menu->rows(-1))
            if (!v.toMap().value("separator").toBool()) texts << v.toMap().value("text").toString();
        QCOMPARE(texts, QStringList({"Hide Writer", "Quit Writer"}));
        QVERIFY(r->menu->press(r->menu->serial(), "app.quit"));
        QTRY_VERIFY(r->verbs.contains(QStringList({"close", "a"})));
        QCOMPARE(r->verbs.size(), 1);
    }
    void appsFromElsewhereGetNoMenu() {
        auto app = r->app({"File"});
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true, "container:work")});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Writer"));
        QTest::qWait(700);
        QCOMPARE(r->menu->titles(), QStringList());
    }
    void hostileMenusStayInsideTheLimits() {
        auto app = r->app({});
        for (int i = 1; i <= 3000; ++i)
            app->addItem(0, i, {{"label", QStringLiteral("<b>t\x01</b>") + QString(5000, QLatin1Char('x'))},
                                {"children-display", "submenu"}, {"icon-name", "/etc/passwd"}});
        app->addItem(1, 9001, {{"label", "loop"}, {"children-display", "submenu"}});
        app->addItem(9001, 1, {{"label", "back"}, {"children-display", "submenu"}});
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true)});
        QTRY_VERIFY(!r->menu->titles().isEmpty());
        QVERIFY(r->menu->titles().size() <= 24);
        const QString title = r->menu->titles().first();
        QVERIFY(title.size() <= 40 && !title.contains(QLatin1Char('<')) && !title.contains(QChar(1)));
        QVERIFY(r->menu->rows(0).size() <= 200);
    }
    void lockedHasNoMenusAndRefusesAPress() {
        auto app = r->app({"File"});
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
        const int serial = r->menu->serial();
        r->locked = true;
        r->menu->update();
        QCOMPARE(r->menu->titles(), QStringList());
        QVERIFY(r->menu->rows(-1).isEmpty());
        QVERIFY(!r->menu->press(serial, "m:101"));
        QVERIFY(!r->menu->press(r->menu->serial(), "app.quit"));
    }
    void anOpenMenuSurvivesTheOverlayTakingTheKeyboard() {
        auto app = r->app({"File"});
        const qint64 pid = QCoreApplication::applicationPid();
        r->show({win("a", "org.example.Writer", pid, true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
        QSignalSpy lost(r->menu.get(), &AppMenuController::targetLost);
        r->menu->setOpen(true);
        r->show({win("a", "org.example.Writer", pid, false)});
        QTest::qWait(200);
        QCOMPARE(r->menu->titles(), QStringList({"File"}));
        r->show({});  // the app quit
        QTRY_COMPARE(lost.size(), 1);
        QCOMPARE(r->menu->titles(), QStringList());
    }
    void registrationsSurviveARestartOfTheBar() {
        auto app = r->app({"File"});
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
        QDBusConnection bar = r->bus.connect(QStringLiteral("rig-bar-2"));
        MenuRegistrar again(bar, r->dir.filePath(QStringLiteral("menus.json")));
        again.start();
        QCOMPARE(again.menuFor(QStringLiteral("a")).path, QStringLiteral("/MenuBar/1"));
        QDBusConnection::disconnectFromBus(QStringLiteral("rig-bar-2"));
    }
    void aTaosAppExportsItsMenusAndHidesItsOwn() {
        QDBusConnection c = r->bus.connect(QStringLiteral("rig-taos"));
        r->connections << QStringLiteral("rig-taos");
        MenuExporter window(c);
        QStringList done;
        connect(&window, &MenuExporter::triggered, this, [&done](const QString &id) { done << id; });
        window.setMenus({QVariantMap{{"id", "file"}, {"text", "File"}, {"items", QVariantList{
            QVariantMap{{"id", "file.close"}, {"text", "Close Window"}, {"shortcut", "Ctrl+W"}},
            QVariantMap{{"separator", true}},
            QVariantMap{{"id", "file.print"}, {"text", "Print"}, {"enabled", false}, {"reason", "No printer"}}}}}});
        QTest::qWait(300);
        QVERIFY(!window.shownInBar());  // the bar has no window to draw it for yet
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
        QTRY_VERIFY(window.shownInBar());
        QTRY_COMPARE(r->menu->rows(0).size(), 3);
        const QVariantMap first = r->menu->rows(0).at(0).toMap();
        QCOMPARE(first.value("shortcut").toString(), QStringLiteral("Ctrl+W"));
        const QVariantMap off = r->menu->rows(0).at(2).toMap();
        QCOMPARE(off.value("enabled").toBool(), false);
        QCOMPARE(off.value("reason").toString(), QStringLiteral("No printer"));
        QVERIFY(!r->menu->press(r->menu->serial(), off.value("id").toString()));
        QVERIFY(r->menu->press(r->menu->serial(), first.value("id").toString()));
        QTRY_COMPARE(done, QStringList({"file.close"}));
        // only the bar presses: another program calling the app is not heard
        QDBusMessage m = QDBusMessage::createMethodCall(c.baseService(), window.path(), "com.canonical.dbusmenu", "Event");
        m.setArguments({first.value("id").toString().mid(2).toInt(), "clicked", QVariant::fromValue(QDBusVariant(0)), uint(0)});
        r->bridgeBus.asyncCall(m);
        QTest::qWait(150);
        QCOMPARE(done.size(), 1);
        r->registrar->setActive(false);  // the bar goes, or is told not to show menus
        QTRY_VERIFY(!window.shownInBar());
        QTRY_COMPARE(r->menu->titles(), QStringList());
        r->registrar->setActive(true);
        QTRY_VERIFY(window.shownInBar());
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
    }
    void aWindowTheBarDoesNotDrawKeepsItsMenu() {
        QDBusConnection c = r->bus.connect(QStringLiteral("rig-far"));
        r->connections << QStringLiteral("rig-far");
        MenuExporter window(c);
        window.setMenus({QVariantMap{{"id", "file"}, {"text", "File"}}});
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true, "container:box")});
        QTest::qWait(2500);
        QVERIFY(!window.shownInBar());
        QCOMPARE(r->menu->titles(), QStringList());
    }
    // Qt decides once per process from "does com.canonical.AppMenu.Registrar have an owner", and from 6.10 on
    // then shows the menu nowhere on Wayland. So the name is taken only when other programs' menus are on.
    void theNameOtherProgramsAskForIsTakenOnlyWhenSwitchedOn() {
        const auto owned = [this](const char *name) {
            return r->bridgeBus.interface()->isServiceRegistered(QLatin1String(name)).value();
        };
        r->registrar->setForeign(false);
        QVERIFY(owned("org.taos.AppMenu.Registrar"));
        QVERIFY(!owned("com.canonical.AppMenu.Registrar"));
        r->registrar->setForeign(true);
        QVERIFY(owned("com.canonical.AppMenu.Registrar"));
        r->registrar->setActive(false);
        QVERIFY(!owned("org.taos.AppMenu.Registrar"));
        QVERIFY(!owned("com.canonical.AppMenu.Registrar"));
    }
    // A program that already handed its menu over keeps it in the bar: it has it nowhere else.
    void switchingOffNeverTakesAMenuAway() {
        auto app = r->app({"File"}, 7);
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
        r->registrar->setForeign(false);
        r->registrar->setActive(false);
        QTest::qWait(200);
        QCOMPARE(r->menu->titles(), QStringList({"File"}));
    }
    void closingOneWindowLeavesTheOtherItsMenu() {
        QDBusConnection c = r->bus.connect(QStringLiteral("rig-two"));
        r->connections << QStringLiteral("rig-two");
        const qint64 pid = QCoreApplication::applicationPid();
        const QVariantList menus{QVariantMap{{"id", "file"}, {"text", "File"}}};
        auto first = std::make_unique<MenuExporter>(c);
        first->setMenus(menus);
        r->show({win("a", "org.example.Writer", pid, true)});
        QTRY_VERIFY(first->shownInBar());
        auto second = std::make_unique<MenuExporter>(c);
        second->setMenus(menus);
        r->show({win("a", "org.example.Writer", pid, false), win("b", "org.example.Writer", pid, true)});
        QTRY_VERIFY(second->shownInBar());
        second.reset();
        r->show({win("a", "org.example.Writer", pid, true)});
        QTest::qWait(700);
        QVERIFY(first->shownInBar());
        QTRY_COMPARE(r->menu->titles(), QStringList({"File"}));
    }
    void aWindowClosedBeforeTheBarShowedItIsNotCounted() {
        QDBusConnection c = r->bus.connect(QStringLiteral("rig-gone"));
        r->connections << QStringLiteral("rig-gone");
        const QVariantList menus{QVariantMap{{"id", "file"}, {"text", "File"}}};
        auto gone = std::make_unique<MenuExporter>(c);
        gone->setMenus(menus);
        QTRY_COMPARE(r->registrar->registrations().size(), 1);
        gone.reset();
        QTRY_COMPARE(r->registrar->registrations().size(), 0);
    }
    // Two windows, two menus, and nothing says which is whose: reachable, never drawn as this window's own.
    void uncertainMenusAreUnderTheAppsName() {
        const qint64 pid = QCoreApplication::applicationPid();
        r->show({win("a", "org.example.Writer", pid, true), win("b", "org.example.Writer", pid, false)});
        QTRY_VERIFY(r->menu->hasAppMenu());
        QTest::qWait(1500);  // both windows are old when the menus arrive, together
        auto one = r->app({"File"}, 7);
        auto two = r->app({"Edit"}, 8);
        QTRY_COMPARE(r->registrar->registrations().size(), 2);
        QTest::qWait(700);
        QCOMPARE(r->menu->titles(), QStringList());
        const auto others = [this] {
            QVariantList out;
            for (const QVariant &v : r->menu->rows(-1))
                if (v.toMap().value("text").toString().startsWith("Menus of Writer's other windows")) out << v;
            return out;
        };
        QTRY_COMPARE(others().size(), 2);
        const auto row = [](const QVariantMap &from, int i) { return from.value("rows").toList().value(i).toMap(); };
        QTRY_COMPARE(row(row(others().at(0).toMap(), 0), 0).value("text").toString(), QStringLiteral("File one"));
        QVERIFY(r->menu->press(r->menu->serial(), row(row(others().at(0).toMap(), 0), 0).value("id").toString()));
        QTRY_COMPARE(one->eventCount(), 1);
        QCOMPARE(two->eventCount(), 0);
    }
    void f10AndATappedAltAskForTheMenuAndAltCombinationsDoNot() {
        QDBusConnection c = r->bus.connect(QStringLiteral("rig-keys"));
        r->connections << QStringLiteral("rig-keys");
        MenuExporter window(c);
        QObject target;
        window.watchKeys(&target);
        QSignalSpy asked(&window, &MenuExporter::menuKey);
        const auto key = [&target](QEvent::Type t, int k, Qt::KeyboardModifiers m = {}) {
            QKeyEvent e(t, k, m);
            QCoreApplication::sendEvent(&target, &e);
        };
        key(QEvent::KeyPress, Qt::Key_F10);
        QCOMPARE(asked.size(), 1);
        key(QEvent::KeyPress, Qt::Key_Alt);
        key(QEvent::KeyRelease, Qt::Key_Alt);
        QCOMPARE(asked.size(), 2);
        key(QEvent::KeyPress, Qt::Key_Alt);
        key(QEvent::KeyPress, Qt::Key_F, Qt::AltModifier);
        key(QEvent::KeyRelease, Qt::Key_Alt);
        key(QEvent::KeyPress, Qt::Key_F10, Qt::ShiftModifier);
        QCOMPARE(asked.size(), 2);
    }
    void bridgeGoneShowsNothing() {
        r->show({win("a", "org.example.Writer", 11, true)});
        QTRY_COMPARE(r->menu->appName(), QStringLiteral("Writer"));
        QVERIFY(r->bridgeBus.unregisterService(QStringLiteral("org.taos.KWinBridge")));
        QTRY_COMPARE(r->menu->appName(), QString());
    }
};

QTEST_GUILESS_MAIN(TestAppMenu)
#include "test_appmenu.moc"
