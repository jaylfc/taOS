// SPDX-License-Identifier: AGPL-3.0-or-later
// Real QML offscreen test for GlassPanels::Tracker on taos-launcher (Launcher.qml + Glass.qml)
// with motion ON: 0 blur rects when closed, 1+ rounded blur rects when opened, 0 when closed again,
// and 0 for the full screen style, whose panel is solid.
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "controller.h"
#include "engine.h"
#include "frecency.h"
#include "glass.h"
#include "glasspanels.h"
#include "iconprovider.h"
#include "theme.h"
#include "thememanager.h"

class LauncherGlassTest : public QObject {
    Q_OBJECT
private slots:
    void launcherPanelTrackedWithMotionOnAndClearedOnClose() {
        QTemporaryDir tmp;
        Theme theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.reduceMotion = false;
        to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());
        Style style(&theme);

        taos::search::SearchEngine searchEngine;
        auto frec = std::make_shared<taos::search::Frecency>(tmp.path() + QStringLiteral("/frecency.json"));
        taos::launcher::Controller controller(&searchEngine, frec);
        controller.setLaunchDelay(0);

        QQmlEngine::setObjectOwnership(&controller, QQmlEngine::CppOwnership);
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Style", &style);
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Launcher", &controller);

        QQmlEngine qml;
        qml.addImageProvider(QStringLiteral("icon"), new taos::launcher::IconProvider());
        QQuickView view(&qml, nullptr);
        view.setResizeMode(QQuickView::SizeRootObjectToView);
        view.resize(1280, 720);
        view.setSource(QUrl(QStringLiteral("qrc:/taos/launcher/qml/Launcher.qml")));
        QVERIFY2(view.status() == QQuickView::Ready,
                 qPrintable(view.errors().isEmpty() ? QString() : view.errors().first().toString()));
        view.show();

        // Attach tracker right after show() with motion ON: before controller.show(), panel is hidden -> 0 rects.
        QVector<GlassRect> latest;
        GlassPanels::Tracker tracker(view.rootObject(), [&](const QVector<GlassRect> &r) { latest = r; },
                                     QStringLiteral("glassPanel"), &view);
        QVERIFY(QTest::qWaitForWindowExposed(&view));

        // Open the launcher (search mode): tracker delivers a rounded blur rect for the panel.
        controller.show();
        QTRY_VERIFY_WITH_TIMEOUT(!latest.isEmpty(), 1500);
        const GlassRect openRect = latest.first();
        QVERIFY(openRect.w >= 400);
        QVERIFY(openRect.h >= 60);
        QVERIFY(openRect.rTL >= 12);

        // Close the launcher: once closed/hidden, tracker delivers 0 rects.
        controller.hide();
        QTRY_COMPARE_WITH_TIMEOUT(latest.size(), 0, 1500);

        // A narrow window is the full screen style: its panel is solid, so nothing is blurred behind it.
        view.resize(600, 900);
        controller.show();
        QTRY_COMPARE_WITH_TIMEOUT(GlassPanels::find(view.rootObject()).size(), 1, 1500);
        QTest::qWait(300);
        QCOMPARE(GlassPanels::find(view.rootObject()).size(), 1);
        QCOMPARE(GlassPanels::collect(view.rootObject()).size(), 0);
        QCOMPARE(latest.size(), 0);
    }
};

QTEST_MAIN(LauncherGlassTest)
#include "launcher_test_glass.moc"
