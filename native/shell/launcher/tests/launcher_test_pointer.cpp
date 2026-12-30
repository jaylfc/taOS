// SPDX-License-Identifier: AGPL-3.0-or-later
// A pointer that stands still must not steer the launcher. The real Controller and the real Launcher.qml in a
// shown window, driven only by key and mouse events sent to that window.
#include <QClipboard>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <QtTest>
#include <memory>

#include "actionmenu.h"
#include "appmenu.h"
#include "controller.h"
#include "glass.h"
#include "iconprovider.h"
#include "launcher_test_pointer_support.h"
#include "menucontroller.h"
#include "theme.h"
#include "thememanager.h"

using namespace pointertest;
using namespace taos;
using namespace taos::search;
using taos::launcher::Controller;


class TestPointer : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    Theme m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    std::unique_ptr<Style> m_style;
    SearchEngine m_engine;
    std::shared_ptr<Frecency> m_frec;
    std::shared_ptr<LateProvider> m_late = std::make_shared<LateProvider>();
    std::shared_ptr<AppMenu> m_menu;
    std::shared_ptr<AppsProvider> m_apps;
    std::unique_ptr<Controller> m_c;
    std::unique_ptr<QQmlEngine> m_qml;
    std::unique_ptr<QQuickView> m_view;

    auto *mc() { return m_c->menuController(); }
    void settle() { QTest::qWait(120); QTRY_VERIFY_WITH_TIMEOUT(!m_c->searching(), 2000); QTest::qWait(80); }
    void type(const char *letters) { for (const char *p = letters; *p; ++p) QTest::keyClick(m_view.get(), *p); settle(); }
    void key(Qt::Key k) { QTest::keyClick(m_view.get(), k); settle(); }
    void movePointer(const QPoint &p) { QTest::mouseMove(m_view.get(), p); QTest::qWait(60); }
    bool hidden() { return m_view->cursor().shape() == Qt::BlankCursor; }
    QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
    QQuickItem *item(const std::function<bool(QQuickItem *)> &m) { return findItem(m_view->contentItem(), m); }
    QQuickItem *resultRow(int n) { return item([n](QQuickItem *i) { return has(i, "bodyH") && has(i, "topHit") && i->property("index").toInt() == n; }); }
    QPoint rowPoint(int n) {
        QQuickItem *r = resultRow(n);
        if (!r) return {};
        return r->mapToScene(QPointF(r->width() / 2, r->property("headerH").toReal() + r->property("bodyH").toReal() / 2)).toPoint();
    }
    QColor fill(QQuickItem *tile) {   // the background rectangle of a tile, a row or a button: its hover colour
        if (tile->metaObject()->indexOfProperty("color") >= 0) return tile->property("color").value<QColor>();
        for (QQuickItem *c : tile->childItems()) if (has(c, "color") && has(c, "radius")) return c->property("color").value<QColor>();
        return {};
    }
    void load(const QString &style) {
        m_view.reset();
        m_c->setStyleOverride(style);
        m_view = std::make_unique<QQuickView>(m_qml.get(), nullptr);
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(style == "phone" ? QSize(420, 800) : QSize(1280, 800));
        m_view->setSource(QUrl("qrc:/taos/launcher/qml/Launcher.qml"));
        QCOMPARE(m_view->status(), QQuickView::Ready);
        m_view->show();
        m_view->requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(m_view.get()));
    }
    void reopen() {
        m_c->hide();
        m_c->closeFinished();
        QTest::qWait(30);
        m_c->show();
        settle();
    }
    // the search list with the pointer resting over the third row
    QPoint restOverThirdRow() {
        type("q");
        const QPoint p = rowPoint(2);
        movePointer(p - QPoint(40, 0));
        movePointer(p);
        return p;
    }

private slots:
    void initTestCase() {
        qRegisterMetaType<QList<taos::search::Row>>();
        ThemeManager::Options o;
        o.pinnedTheme = "graphite";
        o.pinnedVariant = "dark";
        o.watch = false;
        o.reduceMotion = true;
        o.appearancePath = m_tmp.path() + "/appearance.json";
        m_themes = std::make_unique<ThemeManager>(&m_theme, o);
        QString err;
        QVERIFY2(m_themes->start(&err), qPrintable(err));
        m_style = std::make_unique<Style>(&m_theme);

        QDir().mkpath(m_tmp.path() + "/apps");
        for (const char *n : { "alpha", "bravo", "charlie", "delta" }) {
            QFile f(m_tmp.path() + "/apps/" + n + ".desktop");
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(QStringLiteral("[Desktop Entry]\nType=Application\nName=%1\nExec=true\nCategories=Network;\n").arg(n).toUtf8());
        }
        QFile pins(m_tmp.path() + "/start.json");
        QVERIFY(pins.open(QIODevice::WriteOnly));
        pins.write(R"({"pinned":["alpha.desktop","bravo.desktop","charlie.desktop","delta.desktop"]})");
        pins.close();
        m_frec = std::make_shared<Frecency>(m_tmp.path() + "/f.json");
        m_apps = std::make_shared<AppsProvider>(m_frec, QStringList{ m_tmp.path() + "/apps" }, "C", QStringList{});
        m_engine.addProvider(std::make_shared<ListProvider>());
        m_engine.addProvider(m_late);
        m_c = std::make_unique<Controller>(&m_engine, m_frec);
        m_c->setLaunchDelay(60000);   // an activated row stays on screen
        m_apps->prepare();
        m_menu = std::make_shared<AppMenu>(m_apps, m_frec, AppMenu::Paths{ m_tmp.path() + "/start.json", m_tmp.path() + "/dock.json" }, false);
        m_c->setMenu(m_menu,
                     std::make_shared<ActionMenu>([](const QString &) { return true; }));
        QQmlEngine::setObjectOwnership(m_c.get(), QQmlEngine::CppOwnership);
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Style", m_style.get());
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Launcher", m_c.get());
        m_qml = std::make_unique<QQmlEngine>();
        m_qml->addImageProvider("icon", new launcher::IconProvider());
    }
    void init() {
        load("centered");
        reopen();
    }
    void cleanup() {
        m_c->hide();
        m_c->closeFinished();
        m_view.reset();
    }
    void cleanupTestCase() { m_qml.reset(); }

    // ---- search results
    void stillPointerDoesNotTakeTheSelectionWhenTheListChanges() {
        restOverThirdRow();
        type("z");
        QCOMPARE(m_c->currentTitle(), QString("qz-0"));
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
    }
    void arrowsGoFromTheirOwnPlaceUnderAStillPointer() {
        restOverThirdRow();
        type("z");
        key(Qt::Key_Down);
        QCOMPARE(m_c->currentIndex(), 1);
        QVERIFY(hidden());
    }
    void realMoveSelectsTheRowUnderThePointerAndShowsIt() {
        const QPoint p = restOverThirdRow();
        type("z");
        movePointer(p + QPoint(10, 0));
        QCOMPARE(m_c->currentIndex(), 2);
        QVERIFY(!hidden());
    }
    void jitterIsNotAMovement() {
        const QPoint p = restOverThirdRow();
        type("z");
        for (int i = 0; i < 6; ++i) movePointer(p + QPoint(i % 2 ? -2 : 2, 0));
        movePointer(p + QPoint(2, 2));
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
    }
    void clickWhileHiddenActsOnTheRowUnderThePointer() {
        restOverThirdRow();
        type("z");
        QVERIFY(hidden());
        QGuiApplication::clipboard()->clear();
        QTest::mouseClick(m_view.get(), Qt::LeftButton, Qt::NoModifier, rowPoint(3));
        QCOMPARE(QGuiApplication::clipboard()->text(), QString("qz-3/0"));
    }
    void openingHidesThePointerAndAnArrivingPointerSelectsNothing() {
        QVERIFY(hidden());
        type("q");
        movePointer(rowPoint(2));   // the first position seen after opening (what a pointer enter reports)
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
    }
    void closingBringsThePointerBackAndReopeningStartsFresh() {
        const QPoint p = restOverThirdRow();
        movePointer(p + QPoint(12, 0));
        QVERIFY(!hidden());
        type("z");
        QVERIFY(hidden());
        m_c->hide();
        QVERIFY(!hidden());
        QVERIFY(!QGuiApplication::overrideCursor());
        m_c->closeFinished();
        m_c->show();
        settle();
        QVERIFY(hidden());
        type("q");
        movePointer(rowPoint(4));   // far from where it was before: still only the first sighting
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
    }
    void theSearchFieldCursorStaysHiddenToo() {
        type("q");
        QQuickItem *field = item([](QQuickItem *i) { return has(i, "cursorPosition") && has(i, "selectByMouse"); });
        QVERIFY(field);
        const QPoint p = centre(field);
        movePointer(p);
        movePointer(p + QPoint(20, 0));
        QVERIFY(!hidden());
        type("z");
        QVERIFY(hidden());
        movePointer(p + QPoint(21, 1));
        QVERIFY(hidden());
        movePointer(p + QPoint(60, 0));
        QVERIFY(!hidden());
    }
    void aMovedOrResizedWindowIsNotAPointerMovement() {
        const QPoint p = restOverThirdRow();
        type("z");
        const QPoint global = m_view->mapToGlobal(p);
        m_view->setPosition(m_view->position() + QPoint(50, 30));
        QTest::qWait(60);
        movePointer(m_view->mapFromGlobal(global));   // same place on the screen, new place in the window
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
        m_view->resize(1100, 700);
        QTest::qWait(60);
        movePointer(p + QPoint(-60, -40));            // the first position after a resize only sets the mark
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
    }

    // what a compositor sends when the surface appears under the pointer, or the pointer comes over from elsewhere
    void aPointerEnterIsNotAMovementAndIsMeasuredFrom() {
        type("q");
        const auto enter = [this](const QPoint &p) {
            QEnterEvent e(p, p, m_view->mapToGlobal(p));
            QCoreApplication::sendEvent(m_view.get(), &e);
            QTest::qWait(30);
        };
        enter(rowPoint(2));
        QEvent leave(QEvent::Leave);
        QCoreApplication::sendEvent(m_view.get(), &leave);
        const QPoint p = rowPoint(4);
        enter(p);
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
        movePointer(p + QPoint(2, 0));
        QCOMPARE(m_c->currentIndex(), 0);
        QVERIFY(hidden());
        movePointer(p + QPoint(5, 0));   // 5 px from where it entered
        QCOMPARE(m_c->currentIndex(), 4);
        QVERIFY(!hidden());
    }
    void aTouchTapActsWhileThePointerIsHidden() {
        restOverThirdRow();
        type("z");
        std::unique_ptr<QPointingDevice> screen(QTest::createTouchDevice());
        QGuiApplication::clipboard()->clear();
        const QPoint p = rowPoint(3);
        QTest::touchEvent(m_view.get(), screen.get()).press(0, p, m_view.get());
        QTest::touchEvent(m_view.get(), screen.get()).release(0, p, m_view.get());
        QTRY_COMPARE(QGuiApplication::clipboard()->text(), QString("qz-3/0"));
    }

    // ---- the list changes under a pointer that was moved earlier and now rests
    void lateResultsDoNotTakeTheSelection_data() {
        QTest::addColumn<int>("row");
        QTest::newRow("third row") << 2;
        QTest::newRow("first row, selected already") << 0;
    }
    void lateResultsDoNotTakeTheSelection() {
        QFETCH(int, row);
        QTest::keyClick(m_view.get(), 'w');
        QTRY_COMPARE(m_c->count(), 5);
        QTest::qWait(80);
        const QPoint p = rowPoint(row);
        movePointer(p - QPoint(40, 0));
        movePointer(p);
        QCOMPARE(m_c->currentIndex(), row);
        QVERIFY(!hidden());
        m_late->go.release();
        settle();
        QCOMPARE(m_c->currentTitle(), QString("w-%1").arg(row));
        QCOMPARE(m_c->currentIndex(), row + 1);
        QVERIFY(hidden());
        movePointer(p + QPoint(2, 0));
        QCOMPARE(m_c->currentIndex(), row + 1);
        QVERIFY(hidden());
        movePointer(p + QPoint(10, 0));
        QCOMPARE(m_c->currentIndex(), row);   // a real move: the row under the pointer again
        QVERIFY(!hidden());
    }
    void anUntouchedSelectionStillFollowsTheTopHit() {
        QTest::keyClick(m_view.get(), 'w');
        QTRY_COMPARE(m_c->count(), 5);
        m_late->go.release();
        settle();
        QCOMPARE(m_c->currentTitle(), QString("late"));
        QCOMPARE(m_c->currentIndex(), 0);
    }
    void theSameListAgainLeavesHoverImmediate() {
        QTest::keyClick(m_view.get(), 'e');
        QTRY_COMPARE(m_c->count(), 5);
        QTest::qWait(80);
        const QPoint p = rowPoint(2);
        movePointer(p - QPoint(40, 0));
        movePointer(p);
        QSignalSpy delivered(m_c.get(), &Controller::rowsChanged);
        m_late->go.release();
        settle();
        QVERIFY(delivered.size() >= 1);
        QVERIFY(!hidden());
        movePointer(rowPoint(3));
        QCOMPARE(m_c->currentIndex(), 3);
    }
    void theWheelIsNotAListChange() {
        m_view->resize(1280, 300);
        type("q");
        QQuickItem *list = item([](QQuickItem *i) { return has(i, "contentY") && has(i, "currentIndex"); });
        QVERIFY(list);
        QVERIFY(list->property("contentHeight").toReal() > list->height() + 40);
        const QPoint p = rowPoint(1);
        const auto wheel = [&](int delta) {
            QWheelEvent e(p, m_view->mapToGlobal(p), QPoint(), QPoint(0, delta), Qt::NoButton, Qt::NoModifier, Qt::NoScrollPhase, false);
            QCoreApplication::sendEvent(m_view.get(), &e);
            QTest::qWait(400);
        };
        const qreal top = list->property("contentY").toReal();
        wheel(-120);
        QVERIFY(list->property("contentY").toReal() > top);
        QVERIFY(hidden());
        QCOMPARE(m_c->currentIndex(), 0);
        wheel(120);
        movePointer(p - QPoint(40, 0));
        movePointer(p);
        QVERIFY(!hidden());
        wheel(-120);
        QVERIFY(!hidden());
    }
    void anAppArrivingInTheMenuKeepsTheSelectedAppAndClosesTheGuard() {
        load("anchored");
        reopen();
        const auto row = [this] { return item([](QQuickItem *i) { return has(i, "appId") && !has(i, "firstInSection") && !has(i, "showGroup") && i->property("appId").toString() == "bravo.desktop"; }); };
        QVERIFY(row());
        const QPoint p = centre(row());
        movePointer(p - QPoint(40, 0));
        movePointer(p);
        QCOMPARE(mc()->zone(), QString("all"));
        QCOMPARE(mc()->currentName(), QString("bravo"));
        QFile f(m_tmp.path() + "/apps/aardvark.desktop");
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("[Desktop Entry]\nType=Application\nName=aardvark\nExec=true\nCategories=Network;\n");
        f.close();
        const int before = mc()->allCount();
        m_apps->prepare();
        m_menu->refresh();
        QTest::qWait(150);
        const bool arrived = mc()->allCount() == before + 1;
        QFile::remove(f.fileName());
        const QString name = mc()->currentName();
        const bool blank = hidden();
        m_apps->prepare();
        m_menu->refresh();
        QVERIFY(arrived);
        QCOMPARE(name, QString("bravo"));
        QVERIFY(blank);
    }

    // ---- the actions of a result
    void stillPointerDoesNotChooseAnAction() {
        type("q");
        key(Qt::Key_Tab);
        QQuickItem *third = item([](QQuickItem *i) { return i->property("modelData").toString() == "Action 2"; });
        QVERIFY(third);
        const QPoint p = centre(third);
        key(Qt::Key_Tab);                       // back to the list
        movePointer(p - QPoint(30, 0));
        movePointer(p);
        key(Qt::Key_Tab);                       // the actions open under the resting pointer
        movePointer(p + QPoint(1, 1));
        QCOMPARE(m_c->actionIndex(), 0);
        key(Qt::Key_Down);
        movePointer(p + QPoint(2, 0));
        QCOMPARE(m_c->actionIndex(), 1);
        movePointer(p + QPoint(10, 0));
        QCOMPARE(m_c->actionIndex(), 2);
    }

    // ---- the app menu, every style
    void stillPointerDoesNotSelectInTheMenu_data() {
        QTest::addColumn<QString>("style");
        for (const char *s : { "centered", "anchored", "ring", "text", "phone" }) QTest::newRow(s) << QString(s);
    }
    void stillPointerDoesNotSelectInTheMenu() {
        QFETCH(QString, style);
        load(style);
        reopen();
        QQuickItem *tile = item([](QQuickItem *i) { return has(i, "appId") && !has(i, "firstInSection") && i->property("appId").toString() == "charlie.desktop"; });
        QVERIFY(tile);
        const QPoint p = centre(tile);
        movePointer(p);                         // arrives: nothing selected, nothing lit
        movePointer(p + QPoint(1, 0));
        QCOMPARE(mc()->zone(), QString());
        if (style != "text") QCOMPARE(fill(tile).alpha(), 0);
        QVERIFY(hidden());
        movePointer(p + QPoint(9, 0));
        QVERIFY(!mc()->zone().isEmpty());
        QCOMPARE(mc()->currentName(), QString("charlie"));
        QVERIFY(!hidden());
        key(Qt::Key_Down);
        QVERIFY(hidden());
        const QString zone = mc()->zone();
        const int index = mc()->index();
        movePointer(p + QPoint(8, 0));          // jitter after a key leaves the keyboard's choice alone
        QCOMPARE(mc()->zone(), zone);
        QCOMPARE(mc()->index(), index);
    }
    void footerButtonsDoNotLightOrSelectUnderAStillPointer() {
        QQuickItem *b = item([](QQuickItem *i) { return i->property("modelData").toString() == "power" && has(i, "label"); });
        QVERIFY(b);
        const QPoint p = centre(b);
        movePointer(p);
        movePointer(p + QPoint(1, 0));
        QCOMPARE(mc()->zone(), QString());
        QCOMPARE(fill(b).alpha(), 0);
        movePointer(p + QPoint(8, 0));
        QCOMPARE(mc()->zone(), QString("footer"));
    }
    void stillPointerDoesNotChooseInTheContextSheet() {
        key(Qt::Key_Down);
        key(Qt::Key_Menu);
        QVERIFY(mc()->contextOpen());
        const QString last = mc()->contextLabels().last();
        const auto entry = [&] { return item([&](QQuickItem *i) { return has(i, "danger") && i->property("modelData").toString() == last; }); };
        QVERIFY(entry());
        const QPoint p = centre(entry());
        key(Qt::Key_Escape);
        movePointer(p - QPoint(30, 0));
        movePointer(p);
        key(Qt::Key_Menu);                      // the sheet opens under the resting pointer
        movePointer(p + QPoint(1, 1));
        QCOMPARE(mc()->contextIndex(), 0);
        movePointer(p + QPoint(10, 0));
        QCOMPARE(mc()->contextIndex(), int(mc()->contextLabels().size()) - 1);
    }
    void stillPointerDoesNotChooseInTheActionMenu() {
        type(">");
        auto third = item([](QQuickItem *i) { return has(i, "isGroup") && i->property("index").toInt() == 2; });
        QVERIFY(third);
        const QPoint p = centre(third);
        key(Qt::Key_Backspace);
        movePointer(p - QPoint(30, 0));
        movePointer(p);
        type(">");
        movePointer(p + QPoint(1, 1));
        QCOMPARE(mc()->actionIndex(), 0);
        key(Qt::Key_Down);
        QCOMPARE(mc()->actionIndex(), 1);
        movePointer(p + QPoint(10, 0));
        QCOMPARE(mc()->actionIndex(), 2);
    }
    // A label under one app must not push its icon out of line with its neighbours.
    void iconsOfARowLineUpWhenOneAppHasALabel() {
        auto *pinned = qobject_cast<taos::launcher::AppListModel *>(mc()->pinnedModel());
        QVERIFY(pinned && pinned->count() == 4);
        QList<MenuApp> apps;
        for (int i = 0; i < 4; ++i) apps << *pinned->at(i);
        const auto iconY = [this](const QString &name) {
            QQuickItem *tile = item([&](QQuickItem *i) { return has(i, "labelRoom") && i->property("name").toString() == name; });
            QQuickItem *icon = tile ? findItem(tile, [](QQuickItem *i) { return has(i, "hasIcon") && !has(i, "labelRoom"); }) : nullptr;
            return icon ? icon->mapToScene(QPointF(0, 0)).y() : -1.0;
        };
        QTRY_VERIFY(iconY("alpha") > 0);
        const qreal centred = iconY("alpha");
        QCOMPARE(iconY("bravo"), centred);
        apps[1].locationLabel = QStringLiteral("on studio");
        apps[1].locationKind = taos::LocationKind::Remote;
        pinned->setApps(apps);
        QTRY_VERIFY(iconY("bravo") > 0 && iconY("bravo") < centred);
        QCOMPARE(iconY("alpha"), iconY("bravo"));
        QCOMPARE(iconY("delta"), iconY("bravo"));
        apps[1].locationLabel.clear();
        pinned->setApps(apps);
        QTRY_COMPARE(iconY("alpha"), centred);
    }
    void phoneLocalTileLeavesNoGapWhenSiblingIsRemote() {
        load("phone");
        reopen();
        auto *pinned = qobject_cast<taos::launcher::AppListModel *>(mc()->pinnedModel());
        QVERIFY(pinned && pinned->count() == 4);
        QList<MenuApp> apps;
        for (int i = 0; i < 4; ++i) apps << *pinned->at(i);
        const auto iconY = [this](const QString &name) {
            QQuickItem *tile = item([&](QQuickItem *i) { return has(i, "labelRoom") && i->property("name").toString() == name; });
            QQuickItem *icon = tile ? findItem(tile, [](QQuickItem *i) { return has(i, "hasIcon") && !has(i, "labelRoom"); }) : nullptr;
            return icon ? icon->mapToScene(QPointF(0, 0)).y() : -1.0;
        };
        QTRY_VERIFY(iconY("alpha") > 0);
        const qreal centred = iconY("alpha");
        QCOMPARE(iconY("bravo"), centred);
        apps[1].locationLabel = QStringLiteral("on studio");
        apps[1].locationKind = taos::LocationKind::Remote;
        pinned->setApps(apps);
        const auto label = [this] { return item([](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == QStringLiteral("on studio"); }); };
        QTRY_VERIFY(label());
        QTest::qWait(50);
        for (const char *name : {"alpha", "bravo", "delta"}) QCOMPARE(iconY(QString::fromLatin1(name)), centred);
        // The whole label stands inside its tile: the grid cuts off what hangs out of the last row.
        QQuickItem *tileOfLabel = item([](QQuickItem *i) { return has(i, "labelRoom") && i->property("name").toString() == "bravo"; });
        QVERIFY(tileOfLabel);
        QVERIFY(label()->mapToItem(tileOfLabel, QPointF(0, label()->height())).y() <= tileOfLabel->height());
        QQuickItem *remote = item([](QQuickItem *i) { return has(i, "labelRoom") && i->property("name").toString() == "bravo"; });
        QVERIFY(remote);
        QCOMPARE(remote->property("locationLabel").toString(), QStringLiteral("on studio"));
        QCOMPARE(remote->property("locationKind").toString(), QStringLiteral("remote"));
        apps[1].locationLabel.clear();
        apps[1].locationKind = taos::LocationKind::Host;
        pinned->setApps(apps);
        QTRY_COMPARE(iconY("alpha"), centred);
    }
    // keep last: it records use and moves a pin. The anchored list shows a used app twice (Recent, then its
    // category); a reload must leave the cursor on the copy it was on.
    void aReloadKeepsTheCursorOnTheSameCopyOfAnApp() {
        load("anchored");
        reopen();
        mc()->setSort("category");         // the text style tests leave A-Z, which has no Recent group
        QVERIFY(m_menu->unpin("delta"));   // Recent never shows a pinned app
        for (int i = 0; i < 3; ++i) m_frec->record("app:delta.desktop");
        m_menu->refresh();
        QTest::qWait(120);
        auto &all = mc()->allList();
        QList<int> copies;
        for (int i = 0; i < all.count(); ++i)
            if (all.at(i)->id == "delta.desktop") copies << i;
        QCOMPARE(copies.size(), 2);
        QVERIFY(mc()->nav().select("all", copies.last()));
        QVERIFY(m_menu->unpin("alpha"));
        QTest::qWait(120);
        QCOMPARE(mc()->index(), copies.last());
        QVERIFY(mc()->nav().select("all", copies.first()));
        QVERIFY(m_menu->pin("alpha"));
        QTest::qWait(120);
        QCOMPARE(mc()->index(), copies.first());
    }
};

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("XDG_CONFIG_HOME", "/nonexistent-pointer-test");
    QGuiApplication app(argc, argv);
    TestPointer t;
    return QTest::qExec(&t, argc, argv);
}
#include "launcher_test_pointer.moc"
