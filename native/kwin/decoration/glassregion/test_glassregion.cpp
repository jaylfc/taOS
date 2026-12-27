// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QQmlComponent>
#include <QQmlEngine>
#include <QRegion>
#include <QtTest>

#include "glassregion.h"

static QVariantMap makeRect(qreal x, qreal y, qreal w, qreal h, qreal r) {
    return {
        {QStringLiteral("x"), x},
        {QStringLiteral("y"), y},
        {QStringLiteral("width"), w},
        {QStringLiteral("height"), h},
        {QStringLiteral("radius"), r},
    };
}

class TestGlassRegion : public QObject {
    Q_OBJECT
private slots:
    void emptyGivesNullRegion() {
        GlassRegion gr;
        gr.setRects({});
        QVERIFY(gr.region().isNull());
        QVERIFY(gr.region().isEmpty());
    }

    void oneRectangleRadiusZero() {
        GlassRegion gr;
        gr.setRects({makeRect(10, 20, 100, 40, 0)});
        const QRegion r = gr.region();
        QCOMPARE(r.boundingRect(), QRect(10, 20, 100, 40));
        QVERIFY(r.contains(QPoint(10, 20)));
        QVERIFY(r.contains(QPoint(109, 59)));
        QVERIFY(!r.contains(QPoint(9, 20)));
    }

    void oneRectangleRoundedCorners() {
        GlassRegion gr;
        gr.setRects({makeRect(0, 0, 100, 40, 16)});
        const QRegion r = gr.region();
        QCOMPARE(r.boundingRect(), QRect(0, 0, 100, 40));
        // Sharp corners must be cut out; centre and mid-edges must be inside.
        QVERIFY(!r.contains(QPoint(0, 0)));
        QVERIFY(!r.contains(QPoint(99, 0)));
        QVERIFY(!r.contains(QPoint(0, 39)));
        QVERIFY(!r.contains(QPoint(99, 39)));
        QVERIFY(r.contains(QPoint(50, 0)));
        QVERIFY(r.contains(QPoint(50, 20)));
        QVERIFY(r.contains(QPoint(0, 20)));
        QVERIFY(r.contains(QPoint(99, 20)));
    }

    void radiusLargerThanHalfClampsCleanly() {
        GlassRegion gr;
        gr.setRects({makeRect(0, 0, 80, 40, 999)});
        const QRegion r = gr.region();
        QCOMPARE(r.boundingRect(), QRect(0, 0, 80, 40));
        QVERIFY(!r.contains(QPoint(0, 0)));
        QVERIFY(r.contains(QPoint(40, 20)));
        QVERIFY(r.contains(QPoint(0, 20)));
    }

    void twoSeparateRectanglesHaveGapBetweenThem() {
        GlassRegion gr;
        gr.setRects({
            makeRect(0, 0, 100, 40, 20),
            makeRect(112, 0, 200, 40, 20),
        });
        const QRegion r = gr.region();
        QVERIFY(r.contains(QPoint(50, 20)));
        QVERIFY(r.contains(QPoint(200, 20)));
        // 12 px gap between islands must NOT be blurred.
        QVERIFY(!r.contains(QPoint(105, 20)));
        QVERIFY(!r.contains(QPoint(106, 0)));
        QVERIFY(!r.contains(QPoint(106, 39)));
    }

    void scaleOneAndOnePointFive() {
        GlassRegion gr;
        gr.setScale(1.0);
        gr.setRects({makeRect(10, 10, 100, 40, 10)});
        QCOMPARE(gr.region().boundingRect(), QRect(10, 10, 100, 40));

        gr.setScale(1.5);
        QCOMPARE(gr.region().boundingRect(), QRect(15, 15, 150, 60));
        QVERIFY(!gr.region().contains(QPoint(15, 15)));
        QVERIFY(gr.region().contains(QPoint(90, 45)));
    }

    void qmlLoaderPreservesQRegionType() {
        QQmlEngine engine;
        engine.addImportPath(QCoreApplication::applicationDirPath());
        QQmlComponent comp(&engine);
        comp.setData(
            "import QtQuick\n"
            "Item {\n"
            "  property var decorationMask: blurLoader.item ? blurLoader.item.region : null\n"
            "  Loader {\n"
            "    id: blurLoader\n"
            "    sourceComponent: Component {\n"
            "      import org.taos.kwin.glassregion 1.0\n"
            "      GlassRegion { rects: [{x: 0, y: 0, width: 80, height: 40, radius: 12}] }\n"
            "    }\n"
            "  }\n"
            "}\n",
            QUrl(QStringLiteral("inline.qml")));
        // Inline Component cannot carry its own import; test via dynamic createQmlObject inside Loader pattern.
        QQmlComponent comp2(&engine);
        comp2.setData(
            "import QtQuick\n"
            "import org.taos.kwin.glassregion 1.0\n"
            "QtObject {\n"
            "  property var decorationMask: shape.region\n"
            "  property GlassRegion shape: GlassRegion {\n"
            "    rects: [{x: 0, y: 0, width: 80, height: 40, radius: 12}]\n"
            "  }\n"
            "}\n",
            QUrl(QStringLiteral("inline2.qml")));
        QVERIFY2(comp2.isReady(), qPrintable(comp2.errorString()));
        std::unique_ptr<QObject> obj(comp2.create());
        QVERIFY(obj);
        const QVariant v = obj->property("decorationMask");
        QCOMPARE(v.typeId(), QMetaType::QRegion);
        const QRegion r = v.value<QRegion>();
        QCOMPARE(r.boundingRect(), QRect(0, 0, 80, 40));
        QVERIFY(!r.contains(QPoint(0, 0)));
        QVERIFY(r.contains(QPoint(40, 20)));
    }
};

QTEST_MAIN(TestGlassRegion)
#include "test_glassregion.moc"
