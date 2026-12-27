// SPDX-License-Identifier: AGPL-3.0-or-later
// The real QML: loads Dock.qml with a controller and checks keyboard navigation, tooltips'
// accessible names, and the shell-socket commands (Super+D) end to end.
#include <QGuiApplication>
#include <QIcon>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "dockcontroller.h"
#include "dockipc.h"
#include "iconprovider.h"
#include "theme.h"
#include "thememanager.h"

class DockQml : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    DockController *dock = nullptr;
    QQuickView *view = nullptr;
    QQmlEngine *engine = nullptr;
    static WindowInfo win(int id, const char *app, const char *title, bool focused = false, bool min = false) {
        WindowInfo w; w.id = id; w.appId = QString::fromLatin1(app); w.title = QString::fromLatin1(title); w.focused = focused; w.minimised = min; w.workspace = QStringLiteral("1"); return w;
    }
public:
    // The slots in model order. After a model reset the old delegates linger until their deferred delete runs
    // (how soon depends on the machine), so flush those first and keep one slot per index.
    QList<QQuickItem *> slotItems() {
        QTest::qWait(30);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
        QMap<int, QQuickItem *> byIndex;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->property("accessibleText").isValid() && i->metaObject()->indexOfProperty("kbd") >= 0) byIndex[i->property("index").toInt()] = i;
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(view->rootObject());
        return byIndex.values();
    }
    QQuickItem *appsCell() {
        QQuickItem *found = nullptr;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->property("accessibleText").isValid() && i->metaObject()->indexOfProperty("kbd") >= 0 && i->property("kind").toString() == QLatin1String("apps")) found = i;
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(view->rootObject());
        return found;
    }
private slots:
    void initTestCase() {
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        themes = new ThemeManager(theme, to);
        QVERIFY(themes->start());
        DockController::Options o;
        o.configPath = tmp.path() + QStringLiteral("/dock.json");
        o.modePath = tmp.path() + QStringLiteral("/desktop.json");
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.swaySocket = tmp.path() + QStringLiteral("/none");
        dock = new DockController(o);
        dock->model()->setWindows({win(1, "my.taos.dashboard", "Activity", true), win(2, "foot", "sh"), win(3, "chromium", "b", false, true)});
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        engine = new QQmlEngine;
        engine->addImageProvider(QStringLiteral("dockicon"), new DockIconProvider);
        view = new QQuickView(engine, nullptr);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        QVERIFY2(view->status() == QQuickView::Ready, qPrintable(view->errors().value(0).toString()));
        view->resize(dock->layout().surface);
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view));
    }
    void cleanupTestCase() { delete view; delete engine; delete dock; delete themes; delete theme; }

    void everyItemHasAButtonName() {
        QQuickItem *root = view->rootObject();
        QList<QQuickItem *> buttons;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->property("accessibleText").isValid() && i->metaObject()->indexOfProperty("kbd") >= 0) buttons << i;
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(root);
        QCOMPARE(buttons.size(), dock->model()->items().size());   // one item per model row, the apps item included
        bool found = false;
        for (QQuickItem *b : buttons) if (b->property("accessibleText").toString() == QStringLiteral("Activity (This computer), running, 1 window, focused")) found = true;
        QVERIFY(found);
        for (QQuickItem *b : buttons) {
            QVERIFY2(!b->property("accessibleText").toString().isEmpty(), qPrintable(b->objectName()));
            QVERIFY2(b->objectName().startsWith(QLatin1String("dock-item:")), qPrintable(b->objectName()));   // a stable id for agents
        }
    }
    void superDGrabsTheKeyboardAndArrowsMove() {
        QQuickItem *root = view->rootObject();
        QCOMPARE(root->property("focusIndex").toInt(), -1);
        dock->handleCommand(QStringLiteral("focus"));
        QVERIFY(dock->keyboardActive());
        QCOMPARE(root->property("focusIndex").toInt(), 0);              // the status island, first in the row
        QTest::keyClick(view, Qt::Key_Right);
        QCOMPARE(root->property("focusIndex").toInt(), 1);
        QTest::keyClick(view, Qt::Key_Left);
        QTest::keyClick(view, Qt::Key_Left);                           // wraps to the last item
        const int last = root->property("focusIndex").toInt();
        QCOMPARE(last, dock->model()->rowCount() - 1);
        QTest::keyClick(view, Qt::Key_Right);
        QCOMPARE(root->property("focusIndex").toInt(), 0);
        QTest::keyClick(view, Qt::Key_End);
        QCOMPARE(root->property("focusIndex").toInt(), last);
        QTest::keyClick(view, Qt::Key_Home);
        QCOMPARE(root->property("focusIndex").toInt(), 0);
        // across islands: Ctrl+arrow (or Page Down) jumps to the next island's first item
        QTest::keyClick(view, Qt::Key_Right, Qt::ControlModifier);
        QCOMPARE(dock->model()->items()[root->property("focusIndex").toInt()].key, QStringLiteral("apps:apps"));
        QTest::keyClick(view, Qt::Key_PageDown);
        QCOMPARE(root->property("focusIndex").toInt(), 0);
        QTest::keyClick(view, Qt::Key_Left, Qt::ControlModifier);
        QCOMPARE(dock->model()->items()[root->property("focusIndex").toInt()].key, QStringLiteral("apps:apps"));
        QTest::keyClick(view, Qt::Key_Escape);                        // leaves
        QVERIFY(!dock->keyboardActive());
        QCOMPARE(root->property("focusIndex").toInt(), -1);
    }
    // ---- the apps item: 2x2 accent dots, first in the unified apps island (after status)
    void appsCellIsLeftmostAndNamed() {
        QQuickItem *a = appsCell();
        QVERIFY2(a, "the dock has no apps item");
        QCOMPARE(a->property("kind").toString(), QStringLiteral("apps"));
        QCOMPARE(a->property("accessibleText").toString(), QStringLiteral("Apps, open the app menu"));
        for (QQuickItem *b : slotItems()) {
            const QString zone = b->property("zone").toString();
            if (b != a && (zone == QLatin1String("pinned") || zone == QLatin1String("open")))
                QVERIFY2(a->mapToScene(QPointF(0, 0)).x() < b->mapToScene(QPointF(0, 0)).x(), "the apps item must come before pinned and open apps");
        }
    }
    void clickingTheAppsCellOpensTheLauncher() {
        QStringList spawned, args;
        dock->setLauncherForTests([&](const QString &p, const QStringList &a) { spawned << p; args << a.join(' '); });
        QQuickItem *a = appsCell();
        QVERIFY(a);
        const QPoint at = a->mapToScene(QPointF(a->width() / 2, a->height() / 2)).toPoint();
        QTest::mouseClick(view, Qt::LeftButton, Qt::NoModifier, at);
        QTRY_COMPARE(spawned, QStringList{QStringLiteral("taos-launcher")});
        QCOMPARE(args, QStringList{QStringLiteral("toggle")});
        spawned.clear();
        QSignalSpy menu(dock, &DockController::menuRequested);
        QTest::mouseClick(view, Qt::RightButton, Qt::NoModifier, at);   // its own menu (open, remove), never a launch
        QTRY_COMPARE(menu.count(), 1);
        QVERIFY(spawned.isEmpty());
        QStringList ids;
        for (const QVariant &r : dock->menuRows()) ids << r.toMap().value(QStringLiteral("id")).toString();
        QCOMPARE(ids, (QStringList{QStringLiteral("item-open"), QString(), QStringLiteral("zone-remove")}));
        dock->closeMenu();
    }
    void keyboardReachesTheAppsCellWithHomeAndEnterOpensIt() {
        QStringList spawned;
        dock->setLauncherForTests([&](const QString &p, const QStringList &) { spawned << p; });
        dock->handleCommand(QStringLiteral("focus"));
        QTest::keyClick(view, Qt::Key_End);
        QTest::keyClick(view, Qt::Key_Home);
        QCOMPARE(view->rootObject()->property("focusIndex").toInt(), 0);
        QTest::keyClick(view, Qt::Key_Right, Qt::ControlModifier);   // jumps to apps island (launcher)
        QCOMPARE(dock->model()->items()[view->rootObject()->property("focusIndex").toInt()].key, QStringLiteral("apps:apps"));
        QTest::keyClick(view, Qt::Key_Return);
        QCOMPARE(spawned, QStringList{QStringLiteral("taos-launcher")});
        dock->releaseKeyboard();
    }
    void systemItemsRunTheirAction() {
        QStringList spawned;
        dock->setLauncherForTests([&](const QString &p, const QStringList &a) { spawned << p + QLatin1Char(' ') + a.join(' '); });
        // Overview stays in the dock menu.
        qputenv("TAOS_DOCK_OVERVIEW_CMD", "taos-overview overview");
        dock->openStripMenu(10, 10);
        int ovIdx = -1;
        const QVariantList rows = dock->menuRows();
        for (int i = 0; i < rows.size(); ++i)
            if (rows[i].toMap().value(QStringLiteral("id")).toString() == QLatin1String("overview")) ovIdx = i;
        QVERIFY(ovIdx >= 0);
        dock->invokePath({ovIdx});
        qunsetenv("TAOS_DOCK_OVERVIEW_CMD");
        QCOMPARE(spawned, QStringList{QStringLiteral("taos-overview overview")});
        QVERIFY(!dock->activateKey(QStringLiteral("system:nothing")));
    }
    void enterActivatesTheFocusedItem() {
        QStringList spawned;
        dock->setLauncherForTests([&](const QString &p, const QStringList &) { spawned << p; });
        dock->handleCommand(QStringLiteral("focus"));
        QTest::keyClick(view, Qt::Key_Right, Qt::ControlModifier);       // to the apps island: launcher
        QTest::keyClick(view, Qt::Key_Right);                            // first pinned app: Files, not running
        QCOMPARE(dock->model()->items()[view->rootObject()->property("focusIndex").toInt()].key, QStringLiteral("my.taos.files"));
        QTest::keyClick(view, Qt::Key_Return);
        QCOMPARE(spawned, QStringList{QStringLiteral("taos-files")});
        dock->handleCommand(QStringLiteral("focus"));                  // second press releases
        QVERIFY(!dock->keyboardActive());
    }
    void menuKeyOpensTheMenu() {
        dock->handleCommand(QStringLiteral("focus"));
        QTest::keyClick(view, Qt::Key_Right, Qt::ControlModifier);
        QSignalSpy spy(dock, &DockController::menuRequested);
        QTest::keyClick(view, Qt::Key_Menu);
        QCOMPARE(spy.count(), 1);
        QVERIFY(!dock->menuRows().isEmpty());
        dock->closeMenu();
        // Ctrl+Menu: the dock's own menu, the one with the zones
        QTest::keyClick(view, Qt::Key_Menu, Qt::ControlModifier);
        QCOMPARE(spy.count(), 2);
        QCOMPARE(dock->menuRows().first().toMap().value(QStringLiteral("id")).toString(), QStringLiteral("zones"));
        dock->closeMenu();
        dock->releaseKeyboard();
    }
    void zonesAreDrawnAsPillsInOrderAndAGapOpensTheDockMenu() {
        QQuickItem *root = view->rootObject();
        auto pills = [&] {
            QStringList z;
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                if (i->objectName().startsWith(QLatin1String("dock-zone:")) && i->isVisible()) z << i->objectName().mid(10);
                for (QQuickItem *c : i->childItems()) walk(c);
            };
            walk(root);
            return z;
        };
        QTRY_COMPARE(pills(), (QStringList{QStringLiteral("system"), QStringLiteral("apps")}));
        // a right click between the two pills: the dock's own menu
        const QVariantList z = dock->zoneRects();
        const int gapX = (z[0].toMap().value(QStringLiteral("x")).toInt() + z[0].toMap().value(QStringLiteral("width")).toInt()
                          + z[1].toMap().value(QStringLiteral("x")).toInt()) / 2;
        const QPoint at = QPoint(dock->stripRect().x() + gapX, dock->stripRect().center().y());
        QSignalSpy spy(dock, &DockController::menuRequested);
        QTest::mouseClick(view, Qt::RightButton, Qt::NoModifier, at);
        QTRY_COMPARE(spy.count(), 1);
        QCOMPARE(dock->menuRows().first().toMap().value(QStringLiteral("id")).toString(), QStringLiteral("zones"));
        dock->closeMenu();
        // dividers: one strip, no pills; an empty zone is not drawn
        QVERIFY(dock->settings()->set(QStringLiteral("zoneStyle"), QStringLiteral("dividers")));
        QTRY_VERIFY(pills().isEmpty());
        QCOMPARE(dock->dividers().size(), 1);
        QVERIFY(dock->settings()->set(QStringLiteral("zoneStyle"), QStringLiteral("pills")));
        QVERIFY(dock->settings()->setZoneShown(QStringLiteral("system"), false));
        QTRY_COMPARE(pills().size(), 1);
        QVERIFY(dock->model()->rowForKey(QStringLiteral("system:status")) < 0);
        QVERIFY(dock->settings()->setZoneShown(QStringLiteral("system"), true));
        QTRY_COMPARE(pills().size(), 2);
        view->resize(dock->layout().surface);
    }
    void menuRowsEditTheZonesThroughTheSameFile() {
        // the dock menu's Zones > Open apps switch: written to dock.json, the Open zone goes, the switch then reads off
        dock->openStripMenu(10, 10);
        QCOMPARE(dock->menuRows().first().toMap().value(QStringLiteral("children")).toList().at(2).toMap().value(QStringLiteral("id")).toString(),
                 QStringLiteral("zone-toggle:open"));
        dock->invokePath({0, 2});
        QVERIFY(!dock->settings()->config().zones[2].show);
        QVERIFY(dock->settings()->config().zonesSet);
        DockConfig onDisk;
        QVERIFY(DockConfigFile::read(dock->settings()->path(), &onDisk));
        QCOMPARE(DockZones::summary(onDisk.zones), QStringLiteral("system pinned -open custom"));
        QVERIFY(dock->settings()->setZoneShown(QStringLiteral("open"), true));
        // an item's Remove from Dock
        DockConfig c = dock->settings()->config();
        DockZones::addItem(&c.zones, QStringLiteral("system"), QStringLiteral("search"), 0, nullptr);
        QVERIFY(dock->settings()->replace(c));
        const int search = dock->model()->rowForKey(QStringLiteral("system:search"));
        QVERIFY(search >= 0);
        dock->openMenu(search, 10, 10);
        dock->invokePath({2});
        QCOMPARE(dock->model()->rowForKey(QStringLiteral("system:search")), -1);
    }
    void dragReordersPinnedItems() {
        const auto b = slotItems();
        const int p = dock->model()->pinnedStart();
        QVERIFY(p > 0 && b.size() >= p + 4);
        const QPoint from = b[p]->mapToScene(QPointF(b[p]->width() / 2, b[p]->height() / 2)).toPoint();
        const QPoint to = b[p + 2]->mapToScene(QPointF(b[p + 2]->width() / 2, b[p + 2]->height() / 2)).toPoint();
        QTest::mousePress(view, Qt::LeftButton, Qt::NoModifier, from);
        for (int i = 1; i <= 10; ++i) QTest::mouseMove(view, from + (to - from) * i / 10);
        QTest::mouseRelease(view, Qt::LeftButton, Qt::NoModifier, to);
        QTRY_COMPARE(dock->model()->items()[p + 2].key, QStringLiteral("my.taos.files"));   // Files moved two places along the Pinned zone
        QCOMPARE(dock->settings()->config().pinned.mid(0, 3), (QStringList{QStringLiteral("foot"), QStringLiteral("chromium"), QStringLiteral("my.taos.files")}));
        QVERIFY(dock->settings()->config().pinnedSet);
    }
    void clickDoesNotDragAndRunsTheAction() {
        QStringList spawned;
        dock->setLauncherForTests([&](const QString &p, const QStringList &) { spawned << p; });
        const auto b = slotItems();
        const int idx = dock->model()->rowForKey(QStringLiteral("my.taos.settings"));
        QVERIFY(idx >= 0);
        const QPoint at = b[idx]->mapToScene(QPointF(b[idx]->width() / 2, b[idx]->height() / 2)).toPoint();
        QTest::mouseClick(view, Qt::LeftButton, Qt::NoModifier, at);
        QTRY_COMPARE(spawned, QStringList{QStringLiteral("taos-settings")});
    }
    void magnificationGrowsTowardsThePointer() {
        QVERIFY(dock->settings()->set(QStringLiteral("magnify"), QStringLiteral("true")));
        view->resize(dock->layout().surface);   // what the layer surface would do: headroom around the strip
        QTest::qWait(50);
        const auto b = slotItems();
        auto body = [&](int i) { return b[i]->childItems().value(1); };   // the body item follows the separator rectangle
        const QPoint at = b[1]->mapToScene(QPointF(b[1]->width() / 2, b[1]->height() / 2)).toPoint();
        QTest::mouseMove(view, at);
        QTest::mouseMove(view, at + QPoint(1, 0));
        auto scaleOf = [&](QQuickItem *slot) { for (QQuickItem *c : slot->childItems()) if (c->property("mag").isValid()) return c->property("mag").toDouble(); return 1.0; };
        QTRY_VERIFY(scaleOf(b[1]) > 1.4);
        QVERIFY(scaleOf(b[1]) > scaleOf(b[3]));
        QVERIFY(scaleOf(b[6]) < 1.1);                            // far items barely move
        (void)body;
        QVERIFY(dock->settings()->set(QStringLiteral("magnify"), QStringLiteral("false")));
        view->resize(dock->layout().surface);
        QTRY_COMPARE(scaleOf(b[1]), 1.0);
    }
    void socketCommandsReachTheDock() {
        qputenv("XDG_RUNTIME_DIR", tmp.path().toLocal8Bit());
        DockIpc ipc;
        QVERIFY(ipc.listen());
        QStringList got;
        connect(&ipc, &DockIpc::command, this, [&](const QString &w) { got << w; });
        QString err;
        QVERIFY(DockIpc::send(QStringLiteral("focus"), &err));
        QTRY_COMPARE(got, QStringList{QStringLiteral("focus")});
        QVERIFY(DockIpc::send(QStringLiteral("bogus"), &err));          // unknown words are ignored
        QVERIFY(DockIpc::send(QStringLiteral("reveal"), &err));
        QTRY_COMPARE(got.size(), 2);
        QCOMPARE(got.last(), QStringLiteral("reveal"));
        QVERIFY(DockIpc::send(QStringLiteral("activate system:search"), &err));   // `taos-dock activate <key>`
        QVERIFY(DockIpc::send(QStringLiteral("menu"), &err));                     // `taos-dock menu`
        QVERIFY(DockIpc::send(QStringLiteral("activate"), &err));                 // no key: ignored
        QTRY_COMPARE(got.size(), 4);
        QCOMPARE(got.mid(2), (QStringList{QStringLiteral("activate system:search"), QStringLiteral("menu")}));
        ipc.deleteLater();
        QVERIFY(!DockIpc::send(QStringLiteral("focus"), &err, tmp.path() + QStringLiteral("/nobody.sock")));
    }
    void autohideRevealsOnPointerAndHidesAfterwards() {
        dock->setPointerInside(false);
        QVERIFY(dock->settings()->set(QStringLiteral("autohide"), QStringLiteral("true")));
        QVERIFY(dock->layout().exclusiveZone == 0);
        QTRY_VERIFY(!dock->revealed());
        dock->setPointerInside(true);
        QVERIFY(dock->revealed());
        dock->setPointerInside(false);
        QTRY_VERIFY_WITH_TIMEOUT(!dock->revealed(), 2000);
        QTRY_VERIFY_WITH_TIMEOUT(dock->shrunk(), 2000);   // the surface then shrinks to the edge line
        dock->setPointerInside(true);
        QVERIFY(!dock->shrunk());                          // and is full size again before the strip slides in
        dock->setPointerInside(false);
        QTRY_VERIFY_WITH_TIMEOUT(!dock->revealed(), 2000);
        dock->handleCommand(QStringLiteral("reveal"));
        QVERIFY(dock->revealed());
        dock->handleCommand(QStringLiteral("hide"));
        QVERIFY(!dock->revealed());
        QVERIFY(dock->settings()->set(QStringLiteral("autohide"), QStringLiteral("false")));
        QVERIFY(dock->revealed());
        QVERIFY(dock->layout().exclusiveZone > 0);
    }
};
int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    DockQml t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_dockqml.moc"
