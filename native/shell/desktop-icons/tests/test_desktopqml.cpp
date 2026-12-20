// SPDX-License-Identifier: AGPL-3.0-or-later
// The real QML: Desktop.qml with a controller over an isolated home. Drives it with keys and the pointer the way a
// person does, and checks the files on disk, the accessibility names and the menu overlay.
#include <QAccessible>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <QtTest>

#include "desktopcontroller.h"
#include "desktopmodel.h"
#include "iconprovider.h"
#include "iconsenv.h"
#include "theme.h"
#include "thememanager.h"

class TestDesktopQml : public QObject {
    Q_OBJECT
    IconsHome *home = nullptr;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    DesktopController *desk = nullptr;
    DesktopModel *model = nullptr;
    QQmlEngine *engine = nullptr;
    QQuickView *view = nullptr;

    QQuickItem *find(const QString &name) {
        QQuickItem *found = nullptr;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->objectName() == name && i->isVisible()) found = i;
            for (QQuickItem *c : i->childItems()) if (!found) walk(c);
        };
        walk(view->rootObject());
        return found;
    }
    QQuickItem *tile(const QString &key) { return find(QStringLiteral("desktop-item:") + key); }
    void key(int k, Qt::KeyboardModifiers m = Qt::NoModifier) { QTest::keyClick(view, Qt::Key(k), m); QTest::qWait(20); }
    void type(const QString &s) {   // QTest::keyClicks exists for widgets only
        for (const QChar ch : s) QTest::keyClick(view, ch.toLatin1());
        QTest::qWait(20);
    }

private slots:
    void initTestCase() {
        home = new IconsHome;
        home->write("Alpha.txt", "a");
        home->write("Beta.txt", "b");
        home->mkdir("Projects");
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = home->dir.path() + QStringLiteral("/appearance.json");
        themes = new ThemeManager(theme, to);
        QVERIFY(themes->start());
        DesktopIconProvider::chooseTheme();
        desk = new DesktopController(DesktopController::Options{home->settings(), false});
        qmlRegisterSingletonInstance("Taos.DesktopIcons", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.DesktopIcons", 1, 0, "Desk", desk);
        engine = new QQmlEngine;
        engine->addImageProvider(QStringLiteral("desktopicon"), new DesktopIconProvider);
        model = new DesktopModel(desk, QStringLiteral("TEST-1"), true);
        view = new QQuickView(engine, nullptr);
        view->setInitialProperties({{QStringLiteral("desk"), QVariant::fromValue(model)}});
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DESKTOP_ICONS_QML_DIR "/Desktop.qml")));
        QVERIFY2(view->status() == QQuickView::Ready, qPrintable(view->errors().value(0).toString()));
        view->resize(1280, 720);
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view));
        view->requestActivate();
        QTRY_VERIFY(view->rootObject()->hasActiveFocus());
        QMetaObject::invokeMethod(view->rootObject(), "takeKeys");
    }
    void cleanupTestCase() { delete view; delete model; delete engine; delete desk; delete themes; delete theme; delete home; }

    void tilesAreNamedForPeopleAndAgents() {
        for (const char *k : {"home", "trash", "file:Projects", "file:Alpha.txt", "file:Beta.txt"}) QVERIFY2(tile(k), k);
        QQuickItem *t = tile("file:Projects");
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(t);
        QVERIFY(a);
        QCOMPARE(a->role(), QAccessible::ListItem);
        QCOMPARE(a->text(QAccessible::Name), QStringLiteral("Projects"));
        QCOMPARE(a->text(QAccessible::Description), QStringLiteral("Folder"));
        // the top-right flow: Home in the first cell, at the right edge
        QVERIFY(tile("home")->x() > view->width() / 2);
        QVERIFY(tile("home")->y() < tile("trash")->y());
    }
    void arrowsMoveTheSelection() {
        model->select("home", "only");
        key(Qt::Key_Down);
        QCOMPARE(model->selectedKeys(), QStringList{"trash"});
        key(Qt::Key_Down, Qt::ShiftModifier);
        QCOMPARE(model->selectedCount(), 2);
        key(Qt::Key_Escape);
        QCOMPARE(model->selectedCount(), 0);
    }
    void typeToSelect() {
        model->select("home", "only");
        type("be");
        QTRY_COMPARE(model->selectedKeys(), QStringList{"file:Beta.txt"});
        QTest::qWait(1100);   // the typing buffer resets
    }
    void clickAndRubberBand() {
        QQuickItem *t = tile("file:Alpha.txt");
        const QPointF c = t->mapToScene(QPointF(t->width() / 2, 20));
        QTest::mouseClick(view, Qt::LeftButton, Qt::NoModifier, c.toPoint());
        QCOMPARE(model->selectedKeys(), QStringList{"file:Alpha.txt"});
        QTest::mouseClick(view, Qt::LeftButton, Qt::NoModifier, QPoint(40, 600));   // empty space clears
        QCOMPARE(model->selectedCount(), 0);
        const QPointF h = tile("home")->mapToScene(QPointF(tile("home")->width() / 2, 20));
        const QPointF tr = tile("trash")->mapToScene(QPointF(tile("trash")->width() / 2, 20));
        const QPoint from(int(h.x()) - 70, 2), to(int(tr.x()) + 10, int(tr.y()) + 10);
        QTest::mousePress(view, Qt::LeftButton, Qt::NoModifier, from);
        QTest::mouseMove(view, (from + to) / 2);
        QTest::mouseMove(view, to);
        QTest::mouseRelease(view, Qt::LeftButton, Qt::NoModifier, to);
        QCOMPARE(model->selectedKeys(), (QStringList{"home", "trash"}));
    }
    void renameInPlaceWithF2() {
        model->select("file:Alpha.txt", "only");
        QMetaObject::invokeMethod(view->rootObject(), "takeKeys");
        key(Qt::Key_F2);
        QQuickItem *edit = find("desktop-rename");
        QVERIFY(edit);
        QTRY_VERIFY(edit->hasActiveFocus());
        QCOMPARE(edit->property("selectedText").toString(), QStringLiteral("Alpha"));   // the extension stays out of the selection
        type("Beta");
        key(Qt::Key_Return);
        QTRY_VERIFY(find("desktop-rename"));   // refused: Beta.txt exists, the field stays open with the reason
        QVERIFY(QFile::exists(home->desktop() + "/Alpha.txt"));
        QVERIFY(QFile::exists(home->desktop() + "/Beta.txt"));
        key(Qt::Key_Home);
        type("Gamma ");   // "Gamma Beta.txt"
        key(Qt::Key_Return);
        QTRY_VERIFY(QFile::exists(home->desktop() + "/Gamma Beta.txt"));
        QVERIFY(!QFile::exists(home->desktop() + "/Alpha.txt"));
        QTRY_VERIFY(!find("desktop-rename"));
        QTRY_VERIFY(tile("file:Gamma Beta.txt"));
        QTRY_COMPARE(model->selectedKeys(), QStringList{"file:Gamma Beta.txt"});
    }
    void escapeCancelsRename() {
        model->select("file:Beta.txt", "only");
        QMetaObject::invokeMethod(view->rootObject(), "takeKeys");
        key(Qt::Key_F2);
        QTRY_VERIFY(find("desktop-rename"));
        type("Zeta");
        key(Qt::Key_Escape);
        QTRY_VERIFY(!find("desktop-rename"));
        QVERIFY(QFile::exists(home->desktop() + "/Beta.txt"));
    }
    void deleteMovesToTrash() {
        QSignalSpy errors(desk, &DesktopController::errorRaised);
        model->select("file:Beta.txt", "only");
        QMetaObject::invokeMethod(view->rootObject(), "takeKeys");
        QCOMPARE(model->selectedKeys(), QStringList{"file:Beta.txt"});
        key(Qt::Key_Delete);
        QVERIFY2(errors.isEmpty(), errors.isEmpty() ? "" : qPrintable(errors.first().first().toString()));
        QTRY_VERIFY(QFile::exists(home->trashFiles() + "/Beta.txt"));
        desk->refresh();
        QTRY_VERIFY(!tile("file:Beta.txt"));
        model->select("home", "only");
        key(Qt::Key_Delete);   // Home cannot go to the Trash
        QVERIFY(QFileInfo(home->dir.path()).isDir());
    }
    void dragSnapsAndSaves() {
        QQuickItem *t = tile("file:Projects");
        QVERIFY(t);
        const QPoint from = t->mapToScene(QPointF(t->width() / 2, 20)).toPoint();
        const QPoint to(200, 400);
        QTest::mousePress(view, Qt::LeftButton, Qt::NoModifier, from);
        for (int i = 1; i <= 8; ++i) QTest::mouseMove(view, from + (to - from) * i / 8);
        QTest::mouseRelease(view, Qt::LeftButton, Qt::NoModifier, to);
        const QPoint cell = model->cellOf("file:Projects");
        // the tile's icon centre follows the pointer (it was grabbed 20 px below the tile's top)
        QCOMPARE(cell, model->grid().cellAt(QPointF(to.x(), to.y() - 20 + desk->iconSize() / 2.0)));
        IconSettings saved;
        QVERIFY(IconSettingsFile::read(home->settings(), &saved));
        QCOMPARE(saved.positions.value("TEST-1").value("file:Projects"), cell);
        QTRY_COMPARE(int(tile("file:Projects")->x()), model->grid().cellRect(cell).x());   // snapped to the cell
    }
    void menuKeyAsksForTheMenu() {
        QSignalSpy spy(desk, &DesktopController::menuRequested);
        model->select("file:Projects", "only");
        QMetaObject::invokeMethod(view->rootObject(), "takeKeys");
        key(Qt::Key_Menu);
        QCOMPARE(spy.count(), 1);
        QCOMPARE(spy.first().at(3).toStringList(), QStringList{"file:Projects"});
        model->clearSelection();
        QTest::mouseClick(view, Qt::RightButton, Qt::NoModifier, QPoint(40, 600));
        QCOMPARE(spy.count(), 2);
        QVERIFY(spy.last().at(3).toStringList().isEmpty());   // empty space: the desktop's own menu
    }
    void menuOverlayRunsARow() {
        QQuickView menu(engine, nullptr);
        menu.setInitialProperties({{"anchorX", 100}, {"anchorY", 100}, {"rows", desk->menuRows({})}, {"keys", QStringList()}});
        menu.setResizeMode(QQuickView::SizeRootObjectToView);
        menu.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DESKTOP_ICONS_QML_DIR "/MenuOverlay.qml")));
        QVERIFY2(menu.status() == QQuickView::Ready, qPrintable(menu.errors().value(0).toString()));
        menu.resize(800, 600);
        menu.show();
        QVERIFY(QTest::qWaitForWindowExposed(&menu));
        menu.requestActivate();
        QTRY_VERIFY(menu.rootObject()->hasActiveFocus());
        QSignalSpy done(menu.rootObject(), SIGNAL(done()));
        QTest::keyClick(&menu, Qt::Key_Down);   // New folder
        QTest::keyClick(&menu, Qt::Key_Return);
        QTRY_COMPARE(done.count(), 1);
        QTRY_VERIFY(QFileInfo(home->desktop() + "/New folder").isDir());
        QSignalSpy done2(menu.rootObject(), SIGNAL(done()));
        QTest::keyClick(&menu, Qt::Key_Escape);
        QCOMPARE(done2.count(), 1);
    }
};

QTEST_MAIN(TestDesktopQml)
#include "test_desktopqml.moc"
