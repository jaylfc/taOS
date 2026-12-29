// SPDX-License-Identifier: AGPL-3.0-or-later
// Real QML offscreen tests for GlassPanels::collect on Osd.qml and MenuFrame.qml:
//   - OSD: 0 rects before flash, 1 inset pill rect (12, 12, 236, 60, r=30) while shown, 0 after fade ends.
//   - Bar menu (MenuFrame.qml): final resting rect at full scale (width 348, y == restY) after openAnim finishes.
#include <QDBusConnection>
#include <QFile>
#include <QProcess>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "barmanager.h"
#include "glasspanels.h"
#include "pillservice.h"
#include "pillstore.h"
#include "systemmenu.h"
#include "theme.h"
#include "thememanager.h"

class FakeMenuHost : public QObject {
    Q_OBJECT
public:
    Q_INVOKABLE void finishClose() {}
};

class TestBarGlass : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    FakeMenuHost host;
    QQmlEngine *engine = nullptr;

private slots:
    void initTestCase() {
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.reduceMotion = false;
        to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        themes = new ThemeManager(theme, to);
        QVERIFY(themes->start());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", &host);
        engine = new QQmlEngine;
    }

    void cleanupTestCase() {
        delete engine;
        delete themes;
        delete theme;
    }

    void osdInsetPillShownThenClearedAfterFade() {
        QQuickView view(engine, nullptr);
        view.setResizeMode(QQuickView::SizeRootObjectToView);
        view.resize(260, 84);
        view.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/Osd.qml")));
        QVERIFY2(view.status() == QQuickView::Ready, qPrintable(view.errors().isEmpty() ? QString() : view.errors().first().toString()));
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));

        QVector<GlassRect> latest;
        GlassPanels::Tracker tracker(view.rootObject(), [&](const QVector<GlassRect> &r) { latest = r; },
                                     QStringLiteral("osdCard"), &view);

        // Before flash: card opacity is 0 -> 0 blur rects.
        QCOMPARE(latest.size(), 0);

        // Flash volume -> tracker automatically delivers 1 inset pill rect (12, 12, 236, 60, r=30).
        QMetaObject::invokeMethod(static_cast<QObject *>(view.rootObject()), "flash",
                                  Q_ARG(QVariant, QStringLiteral("volume")),
                                  Q_ARG(QVariant, 50),
                                  Q_ARG(QVariant, false));
        QTRY_COMPARE_WITH_TIMEOUT(latest.size(), 1, 1000);
        const GlassRect r = latest.first();
        QCOMPARE(r.x, 12);
        QCOMPARE(r.y, 12);
        QCOMPARE(r.w, 236);
        QCOMPARE(r.h, 60);
        QCOMPARE(r.rTL, 30);

        // Wait for hideTimer (1400 ms) + fade (260 ms) -> tracker delivers 0 blur rects.
        QTRY_COMPARE_WITH_TIMEOUT(latest.size(), 0, 3000);
    }

    void barMenuTrackerReachesFinalRestingRectWithMotionOn() {
        QQuickView view(engine, nullptr);
        view.setResizeMode(QQuickView::SizeRootObjectToView);
        view.resize(1280, 720);
        view.setInitialProperties({
            {QStringLiteral("barHeight"), 40},
            {QStringLiteral("barEdge"), QStringLiteral("top")},
            {QStringLiteral("anchorRight"), 1240.0},
            {QStringLiteral("title"), QStringLiteral("Test Menu")},
        });
        view.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/MenuFrame.qml")));
        QVERIFY2(view.status() == QQuickView::Ready, qPrintable(view.errors().isEmpty() ? QString() : view.errors().first().toString()));
        view.show();

        // Attach tracker right after show() with motion ON, touch nothing:
        // panel starts at opacity 0 (0 rects), then openAnim brings it to full scale at y == restY (46).
        QVector<GlassRect> latest;
        GlassPanels::Tracker tracker(view.rootObject(), [&](const QVector<GlassRect> &r) { latest = r; },
                                     QStringLiteral("glassPanel"), &view);
        QCOMPARE(latest.size(), 0);

        QVERIFY(QTest::qWaitForWindowExposed(&view));
        QTRY_VERIFY_WITH_TIMEOUT(latest.size() == 1 && latest.first().w == 348 && latest.first().y == 46, 1500);
        const GlassRect r = latest.first();
        QCOMPARE(r.x, 1240 - 348);
        QVERIFY(r.rTL >= 12);
    }

    void systemMenuOpensLeftAnchoredAndSupportsTypeToFindAndConfirm() {
        SystemMenu::Deps d;
        d.programExists = [](const QString &) { return true; };
        d.launch = [](const QString &, const QStringList &) { return true; };
        d.runCommand = [](const QString &, const QStringList &, std::function<void(int, const QByteArray &)> done) {
            done(0, R"({"available":true,"updates_count":3})");
        };
        d.probeServices = [](SystemMenu::ServiceCaps *c) {
            c->screenSaver = c->kwinShutdown = c->login1Suspend = c->login1Reboot = c->login1PowerOff = true;
        };
        d.powerCall = [](const QString &) { return true; };
        d.lockCall = []() { return true; };
        d.logoutCall = []() { return true; };
        SystemMenu sysMenu(d);
        sysMenu.refresh();
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "SystemMenu", &sysMenu);

        QQuickView view(engine, nullptr);
        view.setResizeMode(QQuickView::SizeRootObjectToView);
        view.resize(1920, 1080);
        view.setInitialProperties({
            {QStringLiteral("barHeight"), 34},
            {QStringLiteral("barEdge"), QStringLiteral("top")},
            {QStringLiteral("anchorLeft"), true},
            {QStringLiteral("anchorX"), 12.0},
        });
        view.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/SystemMenu.qml")));
        QVERIFY2(view.status() == QQuickView::Ready, qPrintable(view.errors().isEmpty() ? QString() : view.errors().first().toString()));
        view.show();

        QVector<GlassRect> latest;
        GlassPanels::Tracker tracker(view.rootObject(), [&](const QVector<GlassRect> &r) { latest = r; },
                                     QStringLiteral("glassPanel"), &view);
        QVERIFY(QTest::qWaitForWindowExposed(&view));
        QTRY_VERIFY_WITH_TIMEOUT(latest.size() == 1 && latest.first().x == 12 && latest.first().y == 40, 1500);
        QCOMPARE(latest.first().w, 276);

        // Type-to-find "sto" focuses the Store row.
        QTest::keyClick(&view, Qt::Key_S);
        QTest::keyClick(&view, Qt::Key_T);
        QTest::keyClick(&view, Qt::Key_O);
        QQuickItem *storeRow = view.rootObject()->findChild<QQuickItem *>(QStringLiteral("sysRow_store"));
        QVERIFY(storeRow);
        QTRY_VERIFY(storeRow->hasActiveFocus());

        // Arming restart shows the confirmation card; Escape cancels it without closing.
        sysMenu.requestConfirm(QStringLiteral("restart"));
        QQuickItem *confirmCard = view.rootObject()->findChild<QQuickItem *>(QStringLiteral("confirmCard"));
        QVERIFY(confirmCard && confirmCard->isVisible());
        QTest::keyClick(&view, Qt::Key_Escape);
        QTRY_VERIFY(sysMenu.armedAction().isEmpty());
    }

    void barManagerShowOsdFeedsPilldVolumeAndBrightness() {
        const QString dbusBin = QStringLiteral(TAOS_DBUS_DAEMON);
        if (dbusBin.isEmpty() || !QFile::exists(dbusBin)) QSKIP("dbus-daemon not available");

        QProcess busProc;
        busProc.start(dbusBin, {QStringLiteral("--session"), QStringLiteral("--print-address=1"), QStringLiteral("--nofork")});
        QVERIFY(busProc.waitForStarted(3000));
        QVERIFY(busProc.waitForReadyRead(3000));
        const QString addr = QString::fromUtf8(busProc.readLine()).trimmed();
        QVERIFY(!addr.isEmpty());

        {
            QDBusConnection srvBus = QDBusConnection::connectToBus(addr, QStringLiteral("bar-pilld-srv"));
            QDBusConnection barBus = QDBusConnection::connectToBus(addr, QStringLiteral("bar-pilld-cli"));
            QVERIFY(srvBus.isConnected() && barBus.isConnected());

            Taos::Pilld::PillStore store;
            store.setLocked(false);
            store.setVolumeTtlMs(0);
            Taos::Pilld::PillService service(&store);
            QVERIFY(service.attach(srvBus));

            BarManager::Options opts;
            opts.theme = theme;
            opts.pilldBusName = QStringLiteral("bar-pilld-cli");
            BarManager mgr(opts);
            mgr.showOsd(QStringLiteral("volume"), 72, false);
            mgr.showOsd(QStringLiteral("brightness"), 45, false);

            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 2, 2000);
            bool sawVol = false, sawBright = false;
            for (const auto &it : store.orderedItems()) {
                if (it.kind == Taos::Pilld::PillKind::Volume && it.percent == 72 && !it.muted) sawVol = true;
                if (it.kind == Taos::Pilld::PillKind::Brightness && it.percent == 45) sawBright = true;
            }
            QVERIFY(sawVol);
            QVERIFY(sawBright);
        }
        QDBusConnection::disconnectFromBus(QStringLiteral("bar-pilld-srv"));
        QDBusConnection::disconnectFromBus(QStringLiteral("bar-pilld-cli"));
        busProc.terminate();
        busProc.waitForFinished(3000);
    }
};

QTEST_MAIN(TestBarGlass)
#include "test_bar_glass.moc"
