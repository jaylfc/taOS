// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "layout.h"

class LayoutTest : public QObject {
    Q_OBJECT
private slots:
    void gapFromConfigThenEnvThenDefault() {
        // dock.json "gap" wins; else the session default $TAOS_DOCK_GAP (the KWin session sets 14); else 14
        qunsetenv("TAOS_DOCK_GAP");
        QCOMPARE(DockLayout::resolveGap(-1), 14);
        qputenv("TAOS_DOCK_GAP", "4");
        QCOMPARE(DockLayout::resolveGap(-1), 4);
        QCOMPARE(DockLayout::resolveGap(6), 6);      // the person's own setting beats the session default
        QCOMPARE(DockLayout::resolveGap(0), 0);      // zero is a setting, not "unset"
        qputenv("TAOS_DOCK_GAP", "99");
        QCOMPARE(DockLayout::resolveGap(-1), 14);    // out of range: ignored
        qputenv("TAOS_DOCK_GAP", "abc");
        QCOMPARE(DockLayout::resolveGap(-1), 14);
        qunsetenv("TAOS_DOCK_GAP");
    }
    void gapInputIsTheLayerMarginUnlessAttached() {
        LayoutInput in;
        in.items = 8; in.gap = 4;
        Layout l = DockLayout::compute(in);
        QCOMPARE(l.gap, 4);
        QCOMPARE(l.margin, 0);                       // outerShadow absorbs up to 14 px of gap inside the surface
        QCOMPARE(l.surface.height() - l.strip.y() - l.strip.height() + l.margin, 4);
        in.attached = true;
        QCOMPARE(DockLayout::compute(in).gap, 0);
        QCOMPARE(DockLayout::compute(in).margin, 0);
    }
    void reservedAreaClearsTheGapOnBothSides() {
        // The reserved area is always stripCross + 2*gap so windows keep the gap clear on BOTH sides.
        LayoutInput in;
        in.items = 8; in.gap = 4;
        Layout l = DockLayout::compute(in);
        QCOMPARE(l.reserved(), l.stripCross + 4 + 4);
        // Attached sits flush on its edge: the zone is the strip alone and there is no margin.
        LayoutInput att = in;
        att.attached = true;
        Layout a = DockLayout::compute(att);
        QCOMPARE(a.exclusiveZone, a.stripCross);
        QCOMPARE(a.reserved(), a.stripCross);
        // Auto-hiding reserves nothing at all.
        LayoutInput ah = in;
        ah.autohide = true;
        QCOMPARE(DockLayout::compute(ah).exclusiveZone, 0);
    }
    void iconSizes() {
        QCOMPARE(DockLayout::iconFor(QStringLiteral("small")), 28);
        QCOMPARE(DockLayout::iconFor(QStringLiteral("medium")), 36);
        QCOMPARE(DockLayout::iconFor(QStringLiteral("large")), 48);
        QCOMPARE(DockLayout::iconFor(QStringLiteral("bogus")), 28);
    }
    void mockupProportionsAndThreeSizes() {
        // small: 40 high, radius 20, icon 28, slot 32, inner padding 14, island gap 9, screen edge 14.
        // medium & large scale the same proportions, radius = half the height.
        struct Expect { const char *sz; int icon; int cross; int rad; int cell; };
        const Expect cases[] = {
            {"small", 28, 40, 20, 32},
            {"medium", 36, 52, 26, 41},
            {"large", 48, 68, 34, 55},
        };
        for (const auto &c : cases) {
            LayoutInput in;
            in.size = QString::fromLatin1(c.sz);
            in.zones = {{6}, {2, 2, 2}};
            const Layout l = DockLayout::compute(in);
            QCOMPARE(l.iconSize, c.icon);
            QCOMPARE(l.stripCross, c.cross);
            QCOMPARE(l.radius, c.rad);
            QCOMPARE(l.radius * 2, l.stripCross);
            QCOMPARE(l.cell, c.cell);
            QCOMPARE(l.gap, 14);
            QCOMPARE(Layout::pillPadding, 14);
            QCOMPARE(Layout::pillGap, 9);
            QCOMPARE(l.zoneRects.size(), 2);
            QCOMPARE(l.zoneRects[1].x() - (l.zoneRects[0].x() + l.zoneRects[0].width()), qRound(9 * c.icon / 28.0));   // gaps scale with the icons
            QCOMPARE(l.zoneRects[0].height(), c.cross);
        }
    }
    void twentyAppsAt1280WideStayInsideScreen() {
        for (const QString &sz : {QStringLiteral("small"), QStringLiteral("medium"), QStringLiteral("large")}) {
            LayoutInput in;
            in.size = sz;
            in.output = QSize(1280, 720);
            QVector<int> apps(21, 2);   // launcher + 20 apps
            in.zones = {{6}, apps};     // status + apps
            const Layout l = DockLayout::compute(in);
            const QPoint pos = l.surfacePos(in.output);
            QVERIFY(pos.x() >= 0);
            QVERIFY(pos.x() + l.surface.width() <= 1280);
            QVERIFY(l.stripMain <= 1280);
        }
    }
    void exclusiveZonePerPositionAndSize_data() {
        QTest::addColumn<QString>("pos");
        QTest::addColumn<QString>("size");
        QTest::addColumn<bool>("attached");
        QTest::addColumn<bool>("autohide");
        QTest::addColumn<int>("zone");
        // strip thickness is 40/52/68; floating dock keeps its 14 px gap clear on BOTH sides
        for (const QString &p : {QStringLiteral("bottom"), QStringLiteral("left"), QStringLiteral("right")}) {
            QTest::newRow(qPrintable(p + "-small-floating")) << p << "small" << false << false << 40 + 14 + 14;
            QTest::newRow(qPrintable(p + "-medium-floating")) << p << "medium" << false << false << 52 + 14 + 14;
            QTest::newRow(qPrintable(p + "-large-floating")) << p << "large" << false << false << 68 + 14 + 14;
            QTest::newRow(qPrintable(p + "-medium-attached")) << p << "medium" << true << false << 52;
            QTest::newRow(qPrintable(p + "-medium-autohide")) << p << "medium" << false << true << 0;
        }
    }
    void exclusiveZonePerPositionAndSize() {
        QFETCH(QString, pos); QFETCH(QString, size); QFETCH(bool, attached); QFETCH(bool, autohide); QFETCH(int, zone);
        LayoutInput in;
        in.position = pos; in.size = size; in.attached = attached; in.autohide = autohide; in.items = 8;
        const Layout l = DockLayout::compute(in);
        QCOMPARE(l.reserved(), zone);
        QCOMPARE(l.anchorBottom, pos == QLatin1String("bottom"));
        QCOMPARE(l.anchorLeft, pos == QLatin1String("left"));
        QCOMPARE(l.anchorRight, pos == QLatin1String("right"));
        QCOMPARE(l.vertical, pos != QLatin1String("bottom"));
    }
    void scaleKeepsLogicalZoneAndRoundsPhysical() {
        LayoutInput in;
        in.items = 8;
        const Layout l = DockLayout::compute(in);
        QCOMPARE(l.reserved(), 68);                          // 40 strip + 14 gap on each side; logical: does not depend on the output scale
        QCOMPARE(l.physicalExclusive(1.0), 68);
        QCOMPARE(l.physicalExclusive(2.0), 136);
        QCOMPARE(l.physicalExclusive(1.25), 85);
        QCOMPARE(l.physical(1.5).width(), int(std::ceil(l.surface.width() * 1.5)));
    }
    void surfaceIsExactlyTheStrip() {
        LayoutInput in;
        in.items = 6; in.separators = 1; in.attached = true;
        const Layout l = DockLayout::compute(in);
        QCOMPARE(l.stripMain, 2 * 14 + 6 * 32 + 14);
        QCOMPARE(l.band, 0);
        QCOMPARE(l.surface, l.strip.size());
        QCOMPARE(l.strip.topLeft(), QPoint(0, 0));
        QCOMPARE(l.margin, 0);
        QCOMPARE(l.hiddenSurface.height(), DockLayout::kTriggerPx);
        QCOMPARE(l.hiddenSurface.width(), l.surface.width());
    }
    void attachedIsFlush() {
        LayoutInput in;
        in.items = 4; in.attached = true;
        const Layout l = DockLayout::compute(in);
        QCOMPARE(l.gap, 0);
        QCOMPARE(l.margin, 0);
        QCOMPARE(l.surfacePos(in.output).y() + l.surface.height(), in.output.height());
    }
    void magnifyAddsHeadroomButNoReservation() {
        LayoutInput in;
        in.items = 5;
        in.size = QStringLiteral("medium");
        const Layout plain = DockLayout::compute(in);
        in.magnify = true;
        const Layout mag = DockLayout::compute(in);
        QVERIFY(mag.headroom > 0);
        QVERIFY(mag.surface.height() > plain.surface.height());
        QCOMPARE(mag.exclusiveZone, plain.exclusiveZone);   // headroom is never reserved
        QCOMPARE(plain.stripCross, 52);
    }
    void positionsAreCentredOnTheirEdge() {
        LayoutInput in;
        in.items = 6;
        in.output = QSize(1920, 1080);
        Layout b = DockLayout::compute(in);
        QCOMPARE(b.surfacePos(in.output).y() + b.surface.height() + b.margin, 1080);
        QCOMPARE(b.surfacePos(in.output).x() * 2 + b.surface.width(), 1920);
        in.position = QStringLiteral("left");
        Layout lft = DockLayout::compute(in);
        QCOMPARE(lft.surfacePos(in.output).x(), lft.margin);
        in.position = QStringLiteral("right");
        Layout r = DockLayout::compute(in);
        QCOMPARE(r.surfacePos(in.output).x() + r.surface.width() + r.margin, 1920);
    }
    void tooManyItemsAreClampedToTheOutput() {
        LayoutInput in;
        in.items = 80;
        in.output = QSize(800, 600);
        QVERIFY(DockLayout::compute(in).surface.width() <= 800);
    }
    void inputMaskExcludesTransparentHoverAndShadowMargins() {
        LayoutInput in;
        in.position = QStringLiteral("bottom");
        in.size = QStringLiteral("small");
        in.zones = {{2, 2, 2}, {6}};
        const Layout l = DockLayout::compute(in);
        const QRect mask = l.inputRect();
        // Inside the strip and at the bottom screen edge directly below the strip: accepted.
        QVERIFY(mask.contains(l.strip.center()));
        QVERIFY(mask.contains(QPoint(l.strip.center().x(), l.surface.height() - 1)));
        // 10 px beside the strip (in the 20 px side shadow) and 10 px above the strip (hover headroom): ignored.
        QVERIFY(!mask.contains(QPoint(l.strip.x() - 10, l.strip.center().y())));
        QVERIFY(!mask.contains(QPoint(l.strip.x() + l.strip.width() + 10, l.strip.center().y())));
        QVERIFY(!mask.contains(QPoint(l.strip.center().x(), l.strip.y() - 10)));
    }
};
QTEST_APPLESS_MAIN(LayoutTest)
#include "test_dock_layout.moc"
