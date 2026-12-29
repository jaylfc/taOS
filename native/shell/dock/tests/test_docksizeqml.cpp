// SPDX-License-Identifier: AGPL-3.0-or-later
// The real QML at the new sizes: the two sliders of the dock's settings panel, the drag on the empty space between two
// sections, and the smallest text in the dock.
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "dockcontroller.h"
#include "dockmetrics.h"
#include "iconprovider.h"
#include "pillclient.h"
#include "theme.h"
#include "thememanager.h"

class DockSizeQml : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    DockController *dock = nullptr;
    DockMetrics *metrics = nullptr;
    PillClient *pill = nullptr;
    QQmlEngine *engine = nullptr;

    QString config() const { return tmp.path() + QStringLiteral("/dock.json"); }
    QByteArray bytes() const {
        QFile f(config());
        return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
    }
    static QQuickItem *find(QQuickItem *i, const QString &name) {
        if (i->objectName() == name && i->isVisible()) return i;
        for (QQuickItem *c : i->childItems())
            if (QQuickItem *f = find(c, name)) return f;
        return nullptr;
    }
    std::unique_ptr<QQuickView> show(const char *qml, QSize size = {}) {
        auto v = std::make_unique<QQuickView>(engine, nullptr);
        v->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/") + QLatin1String(qml)));
        if (v->status() != QQuickView::Ready) qWarning() << v->errors();
        v->setResizeMode(QQuickView::SizeRootObjectToView);
        v->resize(size.isValid() ? size : dock->layout().surface);
        v->show();
        (void)QTest::qWaitForWindowExposed(v.get());
        return v;
    }

private slots:
    void initTestCase() {
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        themes = new ThemeManager(theme, to);
        QVERIFY(themes->start());
        DockController::Options o;
        o.configPath = config();
        o.modePath = tmp.path() + QStringLiteral("/desktop.json");
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.swaySocket = tmp.path() + QStringLiteral("/none");
        o.engine = QStringLiteral("sway");
        dock = new DockController(o);
        dock->setOutputSize(QSize(3840, 1200));
        metrics = new DockMetrics(QDBusConnection(QStringLiteral("test-none")));
        metrics->setDisableControllerPoll(true);
        metrics->setTestAgents(true, 3, {true, true, false});
        metrics->setTestCpu(true, 41, {32, 38, 30});
        metrics->setTestMemory(true, 62, QStringLiteral("19.8 GB"));
        metrics->setTestDisk(true, QStringLiteral("1.2 TB"));
        dock->attachMetrics(metrics);
        pill = new PillClient(QDBusConnection(QStringLiteral("test-none")));
        dock->attachPill(pill);
        pill->applyItemsJson(QStringLiteral(R"([{"id":"player:1","kind":"media","playing":true,"title":"Low Tide","artist":"Harbour Lights"}])"));
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", pill);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Metrics", metrics);
        engine = new QQmlEngine;
        engine->addImageProvider(QStringLiteral("dockicon"), new DockIconProvider);
    }
    void cleanupTestCase() { delete engine; delete dock; delete pill; delete metrics; delete themes; delete theme; }
    void init() {
        QVERIFY(dock->settings()->set(QStringLiteral("size"), QStringLiteral("small")));
        QVERIFY(dock->settings()->set(QStringLiteral("magnify"), QStringLiteral("false")));
    }

    void noTextInTheDockIsUnderTenPixels_data() {
        QTest::addColumn<QString>("size");
        QTest::addColumn<QString>("position");
        for (const char *s : {"20", "24", "28", "48", "64"})
            for (const char *p : {"bottom", "left"}) QTest::addRow("%s %s", s, p) << QString::fromLatin1(s) << QString::fromLatin1(p);
    }
    void noTextInTheDockIsUnderTenPixels() {
        QFETCH(QString, size);
        QFETCH(QString, position);
        QVERIFY(dock->settings()->set(QStringLiteral("position"), position));
        QVERIFY(dock->settings()->set(QStringLiteral("size"), size));
        auto v = show("Dock.qml");
        dock->model()->setNotificationCount(7);
        QTest::qWait(50);
        int seen = 0;
        QStringList small;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (!i->isVisible() || i->opacity() == 0) return;
            if (i->inherits("QQuickText") && !i->property("text").toString().isEmpty()) {
                const double scale = i->mapRectToScene(QRectF(0, 0, 100, 100)).height() / 100;
                const double px = i->property("font").value<QFont>().pixelSize() * scale;
                ++seen;
                if (px < 9.95) small << i->property("text").toString() + QStringLiteral(" %1").arg(px);
            }
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(v->rootObject());
        QVERIFY(seen > 0 || position != QLatin1String("bottom"));
        QVERIFY2(small.isEmpty(), qPrintable(small.join(QStringLiteral(", "))));
        QVERIFY(dock->settings()->set(QStringLiteral("position"), QStringLiteral("bottom")));
    }

    // drawn pictures (the rings) keep their whole circle at every size
    void theRingIsWholeAtTheLargestSize() {
        QVERIFY(dock->settings()->set(QStringLiteral("size"), QStringLiteral("64")));
        auto v = show("Dock.qml");
        QQuickItem *ring = find(v->rootObject(), QStringLiteral("metricMemoryRing"));
        QVERIFY(ring);
        QTest::qWait(300);
        const QImage img = v->grabWindow();
        const QRectF r = ring->mapRectToScene(QRectF(0, 0, ring->width(), ring->height()));
        // 62 percent from the top, clockwise: the right and the bottom of the ring are the accent
        auto accentNear = [&](QPointF at) {
            const QColor a = theme->accent();
            for (int dx = -5; dx <= 5; ++dx)
                for (int dy = -5; dy <= 5; ++dy) {
                    const QColor c = img.pixelColor((at + QPointF(dx, dy)).toPoint() * img.devicePixelRatio());
                    if (qAbs(c.red() - a.red()) + qAbs(c.green() - a.green()) + qAbs(c.blue() - a.blue()) < 40) return true;
                }
            return false;
        };
        const double inset = r.width() * 2.6 / 24;
        QVERIFY(accentNear(QPointF(r.right() - inset, r.center().y())));
        QVERIFY(accentNear(QPointF(r.center().x(), r.bottom() - inset)));
    }
    void theArtistIsNotCutOffAtSmallSizes_data() {
        QTest::addColumn<QString>("size");
        for (const char *s : {"20", "24", "28", "64"}) QTest::newRow(s) << QString::fromLatin1(s);
    }
    void theArtistIsNotCutOffAtSmallSizes() {
        QFETCH(QString, size);
        QVERIFY(dock->settings()->set(QStringLiteral("size"), size));
        auto v = show("Dock.qml");
        QQuickItem *artist = find(v->rootObject(), QStringLiteral("pillMediaArtist"));
        QVERIFY(artist);
        QTest::qWait(50);
        QCOMPARE(artist->property("truncated").toBool(), false);
    }

    void draggingTheSpaceBetweenSectionsResizes() {
        auto v = show("Dock.qml");
        QQuickItem *handle = find(v->rootObject(), QStringLiteral("dockSizeHandle"));
        QVERIFY2(handle, "no drag handle in the dock");
        const QVariantList z = dock->zoneRects();
        const QPointF strip = dock->stripRect().topLeft();
        const QPoint at(int(strip.x()) + z[0].toMap()["x"].toInt() + z[0].toMap()["width"].toInt() + 4,
                        int(strip.y()) + dock->stripRect().height() / 2);
        const QByteArray before = bytes();
        QTest::mousePress(v.get(), Qt::LeftButton, {}, at);
        QTest::mouseMove(v.get(), at - QPoint(0, 20));
        QTRY_VERIFY(dock->iconSize() > 28);
        QCOMPARE(bytes(), before);                    // live, not written
        const int shown = dock->iconSize();
        // the surface grew upwards with the dock: the same place on the screen is now further down the surface
        const int oldHeight = v->height();
        v->resize(dock->layout().surface);
        QTRY_COMPARE(int(v->rootObject()->height()), dock->layout().surface.height());
        QTest::mouseRelease(v.get(), Qt::LeftButton, {}, at - QPoint(0, 20) + QPoint(0, v->height() - oldHeight));
        QVERIFY(bytes() != before);
        QVERIFY2(qAbs(QJsonDocument::fromJson(bytes()).object()["size"].toInt() - shown) <= 2, bytes().constData());
    }
    void aPressOnASectionIsNotADrag() {
        auto v = show("Dock.qml");
        const QVariantList z = dock->zoneRects();
        const QPoint at(dock->stripRect().x() + z[0].toMap()["x"].toInt() + 4, dock->stripRect().center().y());
        QTest::mousePress(v.get(), Qt::LeftButton, {}, at);
        QTest::mouseMove(v.get(), at - QPoint(0, 30));
        QCOMPARE(dock->iconSize(), 28);
        QTest::mouseRelease(v.get(), Qt::LeftButton, {}, at - QPoint(0, 30));
    }

    void settingsPanelSliders_data() {
        QTest::addColumn<QString>("name");
        QTest::addColumn<QString>("key");
        QTest::addColumn<int>("atEnd");
        QTest::newRow("size") << "dock-settings-size" << "size" << 64;
        QTest::newRow("magnify") << "dock-settings-magnify" << "magnify" << 100;
    }
    void settingsPanelSliders() {
        QFETCH(QString, name);
        QFETCH(QString, key);
        QFETCH(int, atEnd);
        auto v = show("DockCustomise.qml", QSize(1280, 1080));
        QQuickItem *row = find(v->rootObject(), name);
        QVERIFY2(row, qPrintable(name));
        QTest::qWait(200);
        QQuickItem *slider = find(row, name + QStringLiteral(":slider"));
        QVERIFY(slider);
        const QByteArray before = bytes();
        auto at = [&](double f) { return slider->mapToScene(QPointF(slider->width() * f, slider->height() / 2)).toPoint(); };
        QTest::mousePress(v.get(), Qt::LeftButton, {}, at(0.5));
        QTest::mouseMove(v.get(), at(1.2));
        QCOMPARE(bytes(), before);                    // nothing written while dragging
        if (key == QLatin1String("size")) QCOMPARE(dock->iconSize(), atEnd);
        else QCOMPARE(dock->magnify(), true);
        QTest::mouseRelease(v.get(), Qt::LeftButton, {}, at(1.2));
        QCOMPARE(QJsonDocument::fromJson(bytes()).object()[key].toInt(), atEnd);
        // keyboard: Home is the smallest, written at once
        slider->forceActiveFocus();
        QTest::keyClick(v.get(), Qt::Key_Home);
        QCOMPARE(QJsonDocument::fromJson(bytes()).object()[key].toInt(-1), key == QLatin1String("size") ? 20 : 0);
        QTest::keyClick(v.get(), Qt::Key_Right);
        QVERIFY(QJsonDocument::fromJson(bytes()).object()[key].toInt() > (key == QLatin1String("size") ? 20 : 0));
        // a change made elsewhere moves the knob
        QVERIFY(dock->settings()->set(key, QString::number(atEnd)));
        QCOMPARE(slider->property("value").toInt(), 100);
    }
};

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    DockSizeQml t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_docksizeqml.moc"
