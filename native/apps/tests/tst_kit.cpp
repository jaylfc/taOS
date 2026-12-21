// SPDX-License-Identifier: AGPL-3.0-or-later
// Shared kit geometry, measured on the real components in a real window: icons centred in their buttons, the
// card highlight inside its corners, empty states centred, and 44 px hit areas in a compact (phone) window.
#include <QPointingDevice>

#include "kitprobe.h"

using namespace Qt::StringLiterals;

class TstKit : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void glyphIsCentredWhenAControlStretchesIt()
    {
        KitProbe k;
        auto w = k.window(44, 44, u"Glyph { name: \"x\"; size: 16; color: \"black\"; width: 44; height: 44 }"_s);
        QVERIFY(w);
        const QImage img = w->grabWindow();
        const QRect ink = inkRect(img);
        QVERIFY(!ink.isEmpty());
        const QPointF centre = QRectF(ink).center();
        QVERIFY2(qAbs(centre.x() - 22) <= 1 && qAbs(centre.y() - 22) <= 1,
                 qPrintable(u"ink centred at %1,%2 of 22,22"_s.arg(centre.x()).arg(centre.y())));
    }

    void cardHighlightStaysInsideTheRoundedCorners()
    {
        KitProbe k;
        auto w = k.window(240, 140, u"Rectangle { anchors.fill: parent; color: Look.ground }\n"
                                    "GlassPanel { x: 10; y: 10; width: 200; height: 100 }"_s);
        QVERIFY(w);
        const QImage img = w->grabWindow();
        const QColor ground = img.pixelColor(2, 2);
        // one pixel in from each top corner of the panel is outside its 14 px arc
        QCOMPARE(img.pixelColor(11, 11), ground);
        QCOMPARE(img.pixelColor(208, 11), ground);
        QVERIFY2(img.pixelColor(110, 11) != img.pixelColor(110, 60), "the highlight itself is kept");
    }

    void emptyStateIsCentredInAWideColumn_data()
    {
        QTest::addColumn<QString>("detail");
        QTest::newRow("short") << u"forbidden"_s;
        QTest::newRow("long") << u"An agent is an AI worker that runs in its own container, on this device or another one."_s;
        QTest::newRow("none") << QString();
    }
    void emptyStateIsCentredInAWideColumn()
    {
        QFETCH(QString, detail);
        KitProbe k;
        // the way agents/Main.qml holds it
        auto w = k.window(412, 400, u"ColumnLayout { anchors.centerIn: parent; width: 340\n"
                                    "EmptyState { objectName: \"es\"; Layout.fillWidth: true; glyph: \"shield\"; "
                                    "title: \"No access\"; detail: \"%1\" } }"_s.arg(detail));
        QVERIFY(w);
        auto *es = itemNamed(w->contentItem(), u"es"_s);
        QVERIFY(es);
        for (QQuickItem *child : es->childItems()) {
            if (!child->isVisible())
                continue;
            const qreal centre = child->mapToScene(QPointF(child->width() / 2, 0)).x();
            QVERIFY2(qAbs(centre - 206) <= 1, qPrintable(u"a part is centred at %1, not 206"_s.arg(centre)));
        }
    }

    void touchTargets_data()
    {
        QTest::addColumn<QString>("qml");
        QTest::addColumn<qreal>("visibleHeight");
        QTest::newRow("button") << u"TaosButton { objectName: \"t\"; text: \"Allow\" }"_s << 34.0;
        QTest::newRow("compact button") << u"TaosButton { objectName: \"t\"; text: \"New\"; compact: true }"_s << 26.0;
        QTest::newRow("pill") << u"PillButton { objectName: \"t\"; text: \"Open\" }"_s << 34.0;
        QTest::newRow("compact pill") << u"PillButton { objectName: \"t\"; text: \"Get\"; compact: true }"_s << 28.0;
        QTest::newRow("check") << u"TaosCheck { objectName: \"t\"; text: \"Lead\" }"_s << 26.0;
        QTest::newRow("combo") << u"TaosCombo { objectName: \"t\"; model: [\"a\"] }"_s << 32.0;
        QTest::newRow("field") << u"TaosField { objectName: \"t\"; width: 200 }"_s << 32.0;
    }
    void touchTargets()
    {
        QFETCH(QString, qml);
        QFETCH(qreal, visibleHeight);
        KitProbe k;
        for (const bool phone : {true, false}) {
            auto w = k.window(phone ? 412 : 1200, 600, u"Item { x: 100; y: 100\n%1 }"_s.arg(qml));
            QVERIFY(w);
            auto *t = itemNamed(w->contentItem(), u"t"_s);
            QVERIFY(t);
            QCOMPARE(t->height(), visibleHeight);
            const qreal over = (44 - visibleHeight) / 2 - 1;
            const qreal mid = t->width() / 2;
            QCOMPARE(t->contains({mid, -over}), phone);
            QCOMPARE(t->contains({mid, t->height() + over}), phone);
            QVERIFY(t->contains({mid, t->height() / 2}));
            QVERIFY(!t->contains({mid, -(over + 3)}));
        }
    }

    void aTapJustOutsideACompactButtonClicksIt()
    {
        KitProbe k;
        for (const bool phone : {true, false}) {
            auto w = k.window(phone ? 412 : 1200, 600,
                              u"TaosButton { objectName: \"t\"; x: 100; y: 100; text: \"New\"; compact: true }"_s);
            QVERIFY(w);
            auto *t = itemNamed(w->contentItem(), u"t"_s);
            QVERIFY(t);
            QSignalSpy clicked(t, SIGNAL(clicked()));
            QTest::mouseClick(w.get(), Qt::LeftButton, {}, QPoint(100 + int(t->width() / 2), 93));
            QCOMPARE(clicked.count(), phone ? 1 : 0);
        }
    }

    void segmentsAndHeaderLinksReachFortyFour()
    {
        KitProbe k;
        auto w = k.window(412, 600, u"Segmented { x: 20; y: 100; width: 300; currentId: \"a\"\n"
                                    "model: [{id: \"a\", text: \"Board\"}, {id: \"b\", text: \"Mine\"}] }"_s);
        QVERIFY(w);
        QSignalSpy chosen(w->contentItem()->childItems().value(0), SIGNAL(activated(QString)));
        // the control is 32 px high: 4 px below it is still inside the 44 px target of its 28 px segments
        QTest::mouseClick(w.get(), Qt::LeftButton, {}, QPoint(250, 136));
        QCOMPARE(chosen.count(), 1);
    }

    // a finger arrives as a touch event, not a mouse event: the same reach has to hold for it
    void aFingerJustOutsideASmallControlPressesIt()
    {
        KitProbe k;
        std::unique_ptr<QPointingDevice> finger(QTest::createTouchDevice());
        auto w = k.window(412, 600, u"Item { anchors.fill: parent\n"
                                    "TaosButton { objectName: \"t\"; x: 100; y: 100; text: \"New\"; compact: true }\n"
                                    "Segmented { objectName: \"s\"; x: 20; y: 200; width: 300; currentId: \"a\"\n"
                                    "model: [{id: \"a\", text: \"Board\"}, {id: \"b\", text: \"Mine\"}] } }"_s);
        QVERIFY(w);
        auto *t = itemNamed(w->contentItem(), u"t"_s);
        auto *seg = itemNamed(w->contentItem(), u"s"_s);
        QVERIFY(t && seg);
        QSignalSpy clicked(t, SIGNAL(clicked()));
        QSignalSpy chosen(seg, SIGNAL(activated(QString)));
        for (const QPoint &at : {QPoint(100 + int(t->width() / 2), 93), QPoint(250, 236)}) {
            QTest::touchEvent(w.get(), finger.get()).press(1, at, w.get());
            QTest::touchEvent(w.get(), finger.get()).release(1, at, w.get());
        }
        QCOMPARE(clicked.count(), 1);
        QCOMPARE(chosen.count(), 1);
    }

    void sidebarRowsAreFortyFourOnAPhone()
    {
        KitProbe k;
        for (const bool phone : {true, false}) {
            auto w = k.window(phone ? 412 : 1200, 600, u"SidebarItem { objectName: \"t\"; width: 200; glyph: \"grid\"; text: \"Apps\" }"_s);
            QVERIFY(w);
            auto *t = itemNamed(w->contentItem(), u"t"_s);
            QVERIFY(t);
            QCOMPARE(t->height(), phone ? 44.0 : 34.0);
            // the filled pill stays 34 px
            QCOMPARE(t->property("background").value<QQuickItem *>()->height(), 34.0);
        }
    }
};

QTEST_MAIN(TstKit)
#include "tst_kit.moc"
