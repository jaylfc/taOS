// SPDX-License-Identifier: AGPL-3.0-or-later
// The focused window's name and menus in the bar, over a fake window bridge and fake apps on a private bus.
#include <QtTest>
#include <QJsonDocument>
#include <QStandardPaths>

#include "appmenu_rig.h"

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
