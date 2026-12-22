// SPDX-License-Identifier: AGPL-3.0-or-later
// The real DockManager and Dock.qml on two outputs: each window reads its own output's form factor, also after
// the primary is unplugged.
#include <QtQml>
#include <QtTest>

#include "../../common/tests/twoscreens.h"
#include "dockmanager.h"
#include "iconprovider.h"
#include "theme.h"
#include "thememanager.h"

class TestDockManager : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
private slots:
    void eachOutputKeepsItsOwnFormFactor() {
        QFile cfg(tmp.filePath(QStringLiteral("dock.json")));
        QVERIFY(cfg.open(QIODevice::WriteOnly));
        cfg.write("{\"outputs\": \"all\"}");
        cfg.close();
        Theme theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = tmp.filePath(QStringLiteral("appearance.json"));
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());
        DockController::Options o;
        o.configPath = cfg.fileName();
        o.modePath = tmp.filePath(QStringLiteral("desktop.json"));
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.swaySocket = tmp.filePath(QStringLiteral("none"));
        DockController dock(o);
        QCOMPARE(dock.settings()->outputs(), QStringLiteral("all"));
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());
        QQmlEngine engine;
        engine.addImageProvider(QStringLiteral("dockicon"), new DockIconProvider);
        DockManager mgr(&dock, &engine, &theme);
        mgr.start();

        QScreen *desk = twoscreens::named("desk"), *phone = twoscreens::named("phone");
        QVERIFY(desk && phone);
        QCOMPARE(QGuiApplication::primaryScreen(), desk);
        FormFactor *onDesk = twoscreens::of(mgr.viewFor(desk)), *onPhone = twoscreens::of(mgr.viewFor(phone));
        QVERIFY(onDesk && onPhone);
        QCOMPARE(onDesk->surface(), QStringLiteral("desktop"));
        QCOMPARE(onPhone->surface(), QStringLiteral("phone"));
        QCOMPARE(onPhone->sizeClass(), QStringLiteral("compact"));

        QVERIFY(twoscreens::unplugDesk());
        QCOMPARE(QGuiApplication::primaryScreen(), phone);
        onPhone = twoscreens::of(mgr.viewFor(phone));
        QVERIFY(onPhone);
        QCOMPARE(onPhone->surface(), QStringLiteral("phone"));

        // One monitor, unplugged and plugged in again: no dock is made on Qt's 0x0 stand-in.
        QVERIFY(twoscreens::plug(true, false));
        QCOMPARE(twoscreens::windows("taos-dock"), 1);
        QPlatformScreen *standIn = twoscreens::lastOutputGone();
        QVERIFY(standIn);
        QCOMPARE(twoscreens::windows("taos-dock"), 0);
        QVERIFY(twoscreens::outputsBack(standIn, true, false));
        QCOMPARE(twoscreens::windows("taos-dock"), 1);
        FormFactor *back = twoscreens::of(mgr.viewFor(twoscreens::named("desk")));
        QVERIFY(back);
        QCOMPARE(back->surface(), QStringLiteral("desktop"));
    }
};

int main(int argc, char **argv) {
    QTemporaryDir dir;
    twoscreens::usePlatform(dir);
    QGuiApplication app(argc, argv);
    twoscreens::addTouchScreen();
    TestDockManager t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_dockmanager.moc"
