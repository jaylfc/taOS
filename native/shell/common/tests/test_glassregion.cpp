// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDir>
#include <QRegion>
#include <QWindow>
#include <QtTest>

#include "glassregion.h"
#include "theme.h"
#include "themecatalog.h"

class TestGlassRegionCommon : public QObject {
    Q_OBJECT
private slots:
    void roundedRectStripsCutCornersAndKeepCenter() {
        const QVector<QRect> strips = GlassRegion::roundedRectStrips({10, 20, 100, 40, 20});
        QRegion r;
        for (const QRect &s : strips) r += s;
        QCOMPARE(r.boundingRect(), QRect(10, 20, 100, 40));
        QVERIFY(!r.contains(QPoint(10, 20)));
        QVERIFY(!r.contains(QPoint(109, 20)));
        QVERIFY(!r.contains(QPoint(10, 59)));
        QVERIFY(!r.contains(QPoint(109, 59)));
        QVERIFY(r.contains(QPoint(60, 40)));
        QVERIFY(r.contains(QPoint(10, 40)));
        QVERIFY(r.contains(QPoint(109, 40)));
    }

    void shouldBlurRules() {
        QVERIFY(GlassRegion::shouldBlur(QStringLiteral("translucent"), false, false));
        QVERIFY(!GlassRegion::shouldBlur(QStringLiteral("solid"), false, false));
        QVERIFY(!GlassRegion::shouldBlur(QStringLiteral("raised"), false, false));
        QVERIFY(!GlassRegion::shouldBlur(QStringLiteral("translucent"), true, false));
        QVERIFY(!GlassRegion::shouldBlur(QStringLiteral("translucent"), false, true));
    }

    void contrastSpecMatchesDesign() {
        const ContrastSpec dark = GlassRegion::contrastForVariant(true);
        const ContrastSpec light = GlassRegion::contrastForVariant(false);
        QVERIFY(qFuzzyCompare(dark.saturation, 1.55));
        QVERIFY(qFuzzyCompare(light.saturation, 1.35));
    }

    void shippedThemesReachFourPointFiveContrastOnWhiteAndBlack() {
        const QString themesDir = QStringLiteral(TAOS_COMMON_DIR) + QStringLiteral("/resources/themes");
        const QStringList dirs = QDir(themesDir).entryList(QDir::Dirs | QDir::NoDotAndDotDot);
        QVERIFY(!dirs.isEmpty());
        const QColor white(255, 255, 255);
        const QColor black(0, 0, 0);
        for (const QString &id : dirs) {
            const QString file = themesDir + QLatin1Char('/') + id + QStringLiteral("/theme.json");
            if (!QFileInfo::exists(file)) continue;
            const ThemeParse parsed = parseThemeFile(file, id);
            QVERIFY2(parsed.ok, qPrintable(id + ": " + parsed.message()));
            const ThemeDef &def = parsed.def;
            for (const QString &variant : def.colors.keys()) {
                Theme t;
                QVERIFY(t.apply(def, variant, true));
                const double topW = GlassRegion::contrastOverBackdrop(t.text(), t.glassBlurTop(), white);
                const double topB = GlassRegion::contrastOverBackdrop(t.text(), t.glassBlurTop(), black);
                const double botW = GlassRegion::contrastOverBackdrop(t.text(), t.glassBlurBottom(), white);
                const double botB = GlassRegion::contrastOverBackdrop(t.text(), t.glassBlurBottom(), black);
                QVERIFY2(topW >= 4.5, qPrintable(QStringLiteral("%1/%2 top on white: %3").arg(id, variant).arg(topW)));
                QVERIFY2(topB >= 4.5, qPrintable(QStringLiteral("%1/%2 top on black: %3").arg(id, variant).arg(topB)));
                QVERIFY2(botW >= 4.5, qPrintable(QStringLiteral("%1/%2 bottom on white: %3").arg(id, variant).arg(botW)));
                QVERIFY2(botB >= 4.5, qPrintable(QStringLiteral("%1/%2 bottom on black: %3").arg(id, variant).arg(botB)));
            }
        }
    }

    void offscreenWindowIsSafeNoOp() {
        QWindow w;
        GlassRegion gr(&w);
        QVERIFY(!GlassRegion::compositorSupportsBlur());
        gr.setEnabled(true);
        gr.setDark(true);
        gr.setRects({{0, 0, 200, 40, 20}});
        QVERIFY(!gr.active());
        gr.clear();
    }

    void perCornerRadiiKeepAttachedEdgeSquare() {
        // Attached bottom dock: top corners rounded (r=16), bottom corners flat (0).
        const QVector<QRect> strips = GlassRegion::roundedRectStrips(GlassRect(0, 0, 100, 40, 16, 16, 0, 0));
        QRegion r;
        for (const QRect &s : strips) r += s;
        QCOMPARE(r.boundingRect(), QRect(0, 0, 100, 40));
        // Top corners must be cut out.
        QVERIFY(!r.contains(QPoint(0, 0)));
        QVERIFY(!r.contains(QPoint(99, 0)));
        // Bottom corners must stay square (attached to screen edge).
        QVERIFY(r.contains(QPoint(0, 39)));
        QVERIFY(r.contains(QPoint(99, 39)));
        // Attached left dock: left corners flat, right corners rounded.
        const QVector<QRect> leftStrips = GlassRegion::roundedRectStrips(GlassRect(0, 0, 40, 100, 0, 14, 0, 14));
        QRegion rl;
        for (const QRect &s : leftStrips) rl += s;
        QVERIFY(rl.contains(QPoint(0, 0)));
        QVERIFY(rl.contains(QPoint(0, 99)));
        QVERIFY(!rl.contains(QPoint(39, 0)));
        QVERIFY(!rl.contains(QPoint(39, 99)));
    }

    void qmlPanelContractsForOsdDockMenuAndTip() {
        const QString shellDir = QStringLiteral(TAOS_COMMON_DIR) + QStringLiteral("/..");
        auto readText = [&](const QString &rel) {
            QFile f(shellDir + QLatin1Char('/') + rel);
            if (!f.open(QIODevice::ReadOnly)) return QString();
            return QString::fromUtf8(f.readAll());
        };
        // Finding 1: Osd.qml exposes inset osdCard (margins 12, radius height/2).
        const QString osd = readText(QStringLiteral("bar/qml/Osd.qml"));
        QVERIFY(osd.contains(QStringLiteral("objectName: \"osdCard\"")));
        // Finding 2: barmanager tracks parent scale/y/opacity and uses mapRectToScene.
        const QString barMgr = readText(QStringLiteral("bar/src/barmanager.cpp"));
        QVERIFY(barMgr.contains(QStringLiteral("mapRectToScene")));
        QVERIFY(barMgr.contains(QStringLiteral("scaleChanged")));
        // Finding 3: dock/qml/MenuPanel.qml declares objectName "glassPanel" and radius 12 + blur gradient.
        const QString dockMenu = readText(QStringLiteral("dock/qml/MenuPanel.qml"));
        QVERIFY(dockMenu.contains(QStringLiteral("objectName: \"glassPanel\"")));
        QVERIFY(dockMenu.contains(QStringLiteral("property real radius: 12")));
        QVERIFY(dockMenu.contains(QStringLiteral("Theme.glassBlurTop")));
        // Finding 4: Tip.qml uses blur gradient and radius 7.
        const QString tip = readText(QStringLiteral("dock/qml/Tip.qml"));
        QVERIFY(tip.contains(QStringLiteral("radius: 7")));
        QVERIFY(tip.contains(QStringLiteral("Theme.glassBlurTop")));
        // Finding 6: glassregion.cpp lets Qt commit (no raw wl_surface_commit from GUI thread).
        const QString gr = readText(QStringLiteral("common/glassregion.cpp"));
        QVERIFY(!gr.contains(QStringLiteral("wl_surface_commit(")));
    }
};

QTEST_MAIN(TestGlassRegionCommon)
#include "test_glassregion.moc"
