// SPDX-License-Identifier: AGPL-3.0-or-later
// Real QML offscreen tests for GlassPanels::collect on Osd.qml and MenuFrame.qml:
//   - OSD: 0 rects before flash, 1 inset pill rect (12, 12, 236, 60, r=30) while shown, 0 after fade ends.
//   - Bar menu (MenuFrame.qml): final resting rect at full scale (width 348, y == restY) after openAnim finishes.
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "glasspanels.h"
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
};

QTEST_MAIN(TestBarGlass)
#include "test_bar_glass.moc"
