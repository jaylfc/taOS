// SPDX-License-Identifier: AGPL-3.0-or-later
// Customise the dock in the real QML: dragging and the minus on the dock itself, and the panel by pointer and keyboard.
#include <QAccessible>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "dockcontroller.h"
#include "dockmetrics.h"
#include "iconprovider.h"
#include "pillclient.h"
#include "theme.h"
#include "thememanager.h"

class DockCustomiseQml : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Theme *theme = nullptr;
    DockController *dock = nullptr;
    DockMetrics *metrics = nullptr;
    PillClient *pill = nullptr;
    QQmlEngine *engine = nullptr;
    QStringList spawned;

    QString config() const { return tmp.path() + QStringLiteral("/dock.json"); }
    QByteArray bytes() const { QFile f(config()); return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray(); }
    QStringList stored() const {
        QStringList l;
        for (const QJsonValue &v : QJsonDocument::fromJson(bytes()).object().value(QStringLiteral("sections")).toArray()) l << v.toString();
        return l;
    }
    QStringList sections() const {
        QStringList l;
        for (const QVariant &v : dock->editSections()) l << v.toMap().value(QStringLiteral("id")).toString();
        return l;
    }
    static QQuickItem *find(QQuickItem *i, const QString &name) {
        if (i->objectName() == name && i->isVisible()) return i;
        for (QQuickItem *c : i->childItems())
            if (QQuickItem *f = find(c, name)) return f;
        return nullptr;
    }
    static QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
    std::unique_ptr<QQuickView> show(const char *qml, QSize size = {}) {
        auto v = std::make_unique<QQuickView>(engine, nullptr);
        v->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/") + QLatin1String(qml)));
        if (v->status() != QQuickView::Ready) qWarning() << v->errors();
        v->setResizeMode(QQuickView::SizeRootObjectToView);
        v->resize(size.isValid() ? size : dock->layout().surface);
        v->show();
        (void)QTest::qWaitForWindowExposed(v.get());
        QTest::qWait(250);
        return v;
    }

private slots:
    void init() {
        QFile::remove(config());
        QFile::remove(config() + QStringLiteral(".before-reset"));
        spawned.clear();
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.reduceMotion = true; to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        auto *themes = new ThemeManager(theme, to, theme);
        QVERIFY(themes->start());
        DockController::Options o;
        o.configPath = config();
        o.modePath = tmp.path() + QStringLiteral("/desktop.json");
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.swaySocket = tmp.path() + QStringLiteral("/none");
        o.engine = QStringLiteral("sway");
        dock = new DockController(o);
        dock->setLauncherForTests([this](const QString &p, const QStringList &) { spawned << p; });
        dock->setOutputSize(QSize(1920, 1080));
        metrics = new DockMetrics(QDBusConnection(QStringLiteral("test-none")));
        metrics->setDisableControllerPoll(true);
        metrics->setTestCpu(true, 41, {32, 38, 30});
        metrics->setTestDisk(true, QStringLiteral("1.2 TB"));
        dock->attachMetrics(metrics);
        pill = new PillClient(QDBusConnection(QStringLiteral("test-none")));
        dock->attachPill(pill);
        engine = new QQmlEngine;
        engine->addImageProvider(QStringLiteral("dockicon"), new DockIconProvider(theme));
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", pill);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Metrics", metrics);
    }
    void cleanup() {
        delete engine; delete dock; delete metrics; delete pill; delete theme;
        qmlClearTypeRegistrations();
    }

    void aSectionIsDraggedOnTheDockAndWrittenOnDrop() {
        dock->beginEdit();
        auto v = show("Dock.qml");
        QQuickItem *cpu = find(v->rootObject(), QStringLiteral("dock-section:cpu"));
        QVERIFY2(cpu, "no outline for the processor section");
        const QStringList was = sections();
        const QPoint at = centre(cpu);
        QTest::mousePress(v.get(), Qt::LeftButton, {}, at);
        QTest::mouseMove(v.get(), at + QPoint(20, 0));
        QTest::mouseMove(v.get(), at + QPoint(900, 0));
        QCOMPARE(sections().last(), QStringLiteral("cpu"));
        QVERIFY(bytes().isEmpty());
        QTest::mouseRelease(v.get(), Qt::LeftButton, {}, at + QPoint(900, 0));
        QCOMPARE(stored().last(), QStringLiteral("cpu"));
        QVERIFY(was.last() != QStringLiteral("cpu"));
        QVERIFY(spawned.isEmpty());
    }
    void theMinusRemovesAndTheAppsHaveNone() {
        dock->beginEdit();
        auto v = show("Dock.qml");
        QVERIFY(!find(v->rootObject(), QStringLiteral("dock-section-remove:apps")));
        QQuickItem *minus = find(v->rootObject(), QStringLiteral("dock-section-remove:disk"));
        QVERIFY(minus);
        QTest::mouseClick(v.get(), Qt::LeftButton, {}, centre(minus));
        QVERIFY(!sections().contains(QStringLiteral("disk")));
    }
    void noMinusIsCutOffByTheScreenEdge() {
        for (const char *side : {"bottom", "left", "right"}) {
            QVERIFY(dock->settings()->set(QStringLiteral("position"), QLatin1String(side)));
            QVERIFY(dock->settings()->set(QStringLiteral("attached"), QStringLiteral("true")));
            dock->beginEdit();
            auto v = show("Dock.qml");
            QQuickItem *minus = find(v->rootObject(), QStringLiteral("dock-section-remove:disk"));
            QVERIFY(minus);
            const QRectF r = minus->mapRectToScene(QRectF(0, 0, minus->width(), minus->height()));
            QVERIFY2(r.left() >= 0 && r.top() >= 0 && r.right() <= v->width() && r.bottom() <= v->height(),
                     qPrintable(QStringLiteral("%1: %2,%3 in %4x%5").arg(QLatin1String(side)).arg(r.x()).arg(r.y()).arg(v->width()).arg(v->height())));
            dock->endEdit();
            QTest::qWait(200);   // let the edit layer go before its window does
        }
    }
    void openingAndClosingOverAndOverOnOneDock() {   // the edit layer is made and thrown away each time
        auto v = show("Dock.qml");
        for (int i = 0; i < 6; ++i) {
            dock->beginEdit();
            QTest::qWait(120);
            QVERIFY(find(v->rootObject(), QStringLiteral("dock-section:cpu")));
            dock->endEdit();
            QTest::qWait(120);
            QVERIFY(!find(v->rootObject(), QStringLiteral("dock-section:cpu")));
        }
    }
    void aClickOnAnIconStartsNothing() {
        dock->beginEdit();
        auto v = show("Dock.qml");
        QQuickItem *apps = find(v->rootObject(), QStringLiteral("dock-item:apps:apps"));
        QVERIFY(apps);
        QTest::mouseClick(v.get(), Qt::LeftButton, {}, centre(apps));
        QVERIFY(spawned.isEmpty());
    }
    void theKeyboardMovesRemovesAndCloses() {
        dock->beginEdit();
        auto v = show("DockCustomise.qml", QSize(1920, 1080));
        QVERIFY(v->rootObject());
        QQuickItem *keys = find(v->rootObject(), QStringLiteral("dock-sections-keys"));
        QVERIFY(keys && keys->hasActiveFocus());
        QSignalSpy said(dock, SIGNAL(editSaid(QString)));
        QCOMPARE(dock->editFocus(), QString());           // no ring until a key is used
        QTest::keyClick(v.get(), Qt::Key_Tab);            // the first section, the apps
        QTest::keyClick(v.get(), Qt::Key_Tab);            // and the next one
        const QString second = sections().value(1);
        QCOMPARE(dock->editFocus(), second);
        QTest::keyClick(v.get(), Qt::Key_Right);
        QCOMPARE(sections().value(2), second);
        QCOMPARE(dock->editFocus(), second);
        QVERIFY(keys->hasActiveFocus());
        QVERIFY(said.count() >= 1);
        QVERIFY(said.last().at(0).toString().contains(QStringLiteral("place 3")));
        QTest::keyClick(v.get(), Qt::Key_Delete);
        QVERIFY(!sections().contains(second));
        QTest::keyClick(v.get(), Qt::Key_Escape);
        QVERIFY(!dock->editing());
    }
    void sectionsAreAddedByClickAndByDrag() {
        dock->beginEdit();
        auto v = show("DockCustomise.qml", QSize(1920, 1080));
        QQuickItem *clock = find(v->rootObject(), QStringLiteral("dock-add:clock"));
        QVERIFY2(clock, "the clock is not offered");
        QVERIFY(!find(v->rootObject(), QStringLiteral("dock-add:weather")));
        QVERIFY(!find(v->rootObject(), QStringLiteral("dock-add:memory")));   // nothing to read here
        QTest::mouseClick(v.get(), Qt::LeftButton, {}, centre(clock));
        QVERIFY(sections().contains(QStringLiteral("clock")));
        // drag "search" onto the dock's left end
        QTest::qWait(50);
        QQuickItem *search = find(v->rootObject(), QStringLiteral("dock-add:search"));
        QVERIFY(search);
        const QPointF o = dock->stripOrigin(1920, 1080);
        const QPoint from = centre(search), to(int(o.x()) + 2, int(o.y()) + dock->stripRect().height() / 2);
        const QByteArray before = bytes();
        QTest::mousePress(v.get(), Qt::LeftButton, {}, from);
        QTest::mouseMove(v.get(), from + QPoint(0, 30));
        QTest::mouseMove(v.get(), to);
        QCOMPARE(sections().value(0), QStringLiteral("search"));
        QCOMPARE(bytes(), before);
        QTest::mouseRelease(v.get(), Qt::LeftButton, {}, to);
        QCOMPARE(stored().value(0), QStringLiteral("search"));
    }
    void resetAsksFirstAndCanBeUndone() {
        QVERIFY(dock->settings()->set(QStringLiteral("position"), QStringLiteral("bottom")));
        QVERIFY(dock->settings()->set(QStringLiteral("size"), QStringLiteral("40")));
        dock->beginEdit();
        auto v = show("DockCustomise.qml", QSize(1920, 1080));
        QTest::mouseClick(v.get(), Qt::LeftButton, {}, centre(find(v->rootObject(), QStringLiteral("dock-reset"))));
        QCOMPARE(dock->sizePx(), 40);                       // asked, not done
        QTest::qWait(50);
        QQuickItem *yes = find(v->rootObject(), QStringLiteral("dock-reset-confirm"));
        QVERIFY(yes);
        QTest::mouseClick(v.get(), Qt::LeftButton, {}, centre(yes));
        QCOMPARE(dock->sizePx(), 28);
        QTest::qWait(50);
        QQuickItem *undo = find(v->rootObject(), QStringLiteral("dock-undo"));
        QVERIFY(undo);
        QTest::mouseClick(v.get(), Qt::LeftButton, {}, centre(undo));
        QCOMPARE(dock->sizePx(), 40);
    }
    // Every choice the old settings panel had: click it here, read it in the file.
    void everyLookChoiceReachesTheFile_data() {
        QTest::addColumn<QString>("segment");
        QTest::addColumn<QString>("key");
        QTest::addColumn<QString>("json");
        const auto row = [](const char *segment, const char *key, const char *json) {
            QTest::newRow(segment) << QString::fromLatin1(segment) << QString::fromLatin1(key) << QString::fromLatin1(json);
        };
        row("dock-look-position:left", "position", "\"left\"");
        row("dock-look-style:dividers", "zoneStyle", "\"dividers\"");
        row("dock-look-edge:true", "attached", "true");
        row("dock-look-screens:all", "outputs", "\"all\"");
        row("dock-look-hide:always", "autohide", "true");
        row("dock-look-hide:never", "hideInTiling", "false");
        row("dock-look-apps:pinned", "zones", "false");
        row("dock-look-apps:open", "zones", "false");
    }
    void everyLookChoiceReachesTheFile() {
        QFETCH(QString, segment);
        QFETCH(QString, key);
        QFETCH(QString, json);
        dock->beginEdit();
        auto v = show("DockCustomise.qml", QSize(1920, 1080));
        QQuickItem *s = find(v->rootObject(), segment);
        QVERIFY(s);
        QTest::mouseClick(v.get(), Qt::LeftButton, {}, centre(s));
        const QJsonValue got = QJsonDocument::fromJson(bytes()).object().value(key);
        if (key == QLatin1String("zones")) {
            const QString zone = segment.section(QLatin1Char(':'), 1);
            bool shown = true;
            for (const QJsonValue &z : got.toArray())
                if (z.toObject().value(QStringLiteral("id")).toString() == zone) shown = z.toObject().value(QStringLiteral("show")).toBool(true);
            QVERIFY(!shown);
        } else {
            QCOMPARE(QString::fromUtf8(QJsonDocument(QJsonArray{got}).toJson(QJsonDocument::Compact)), QStringLiteral("[%1]").arg(json));
        }
    }
    void everyControlIsNamed() {
        dock->beginEdit();
        auto v = show("DockCustomise.qml", QSize(1920, 1080));
        QStringList unnamed;
        int stops = 0;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->isVisible() && i->activeFocusOnTab()) {
                ++stops;
                QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i);
                if (!a || a->text(QAccessible::Name).isEmpty()) unnamed << i->objectName();
            }
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(v->rootObject());
        QVERIFY(stops > 20);
        QCOMPARE(unnamed, QStringList());
        for (const char *n : {"dock-look-position", "dock-look-style", "dock-look-edge", "dock-look-screens", "dock-look-hide",
                              "dock-look-apps", "dock-settings-size", "dock-settings-magnify"})
            QVERIFY2(find(v->rootObject(), QLatin1String(n)), n);
    }
    void thePanelFitsASideDockAndASmallScreen() {
        QVERIFY(dock->settings()->set(QStringLiteral("position"), QStringLiteral("left")));
        dock->beginEdit();
        auto v = show("DockCustomise.qml", QSize(1024, 600));
        QQuickItem *panel = find(v->rootObject(), QStringLiteral("glassPanel"));
        QVERIFY(panel);
        const QRectF r = panel->mapRectToScene(QRectF(0, 0, panel->width(), panel->height()));
        QVERIFY2(r.left() >= dock->stripRect().width() + 14 && r.right() <= 1024 && r.top() >= 0 && r.bottom() <= 600,
                 qPrintable(QStringLiteral("%1,%2 %3x%4").arg(r.x()).arg(r.y()).arg(r.width()).arg(r.height())));
    }
};

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    DockCustomiseQml t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_dockcustomiseqml.moc"
