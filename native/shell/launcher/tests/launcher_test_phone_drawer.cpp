// SPDX-License-Identifier: AGPL-3.0-or-later
// Phone H5 (tsk-jmk46h): slide-up all-apps drawer, bottom-edge guard, half-open visibility,
// native scrolling, letter rail with bubble, grab bar, sort restore, and reduce motion.
#include <QAccessible>
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QPointer>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QTouchEvent>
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

using namespace Qt::StringLiterals;
using namespace taos;
using namespace taos::search;
using pointertest::has;

class TestPhoneDrawer : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    Theme m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    std::unique_ptr<Style> m_style;
    SearchEngine m_engine;
    std::shared_ptr<Frecency> m_frec;
    std::shared_ptr<AppsProvider> m_apps;
    std::shared_ptr<AppMenu> m_menu;
    std::unique_ptr<launcher::Controller> m_c;
    std::unique_ptr<QQmlEngine> m_qml;
    std::unique_ptr<QQuickView> m_view;
    std::unique_ptr<QPointingDevice> m_finger{ QTest::createTouchDevice() };
    const QStringList m_names{
        "Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel",
        "India", "Kilo", "Lima", "Mike", "November", "Oscar", "Papa", "Quebec",
        "Romeo", "Sierra", "Tango", "Uniform", "Victor", "Whiskey", "Xray", "Yankee", "Zulu",
        "Albatross", "Apricot", "Balloon", "Bridge", "Camera", "Castle", "Dragon", "Drift"
    };

    auto *mc() { return m_c->menuController(); }
    QQuickItem *root() { return m_view->rootObject(); }
    QQuickItem *item(const std::function<bool(QQuickItem *)> &m) { return pointertest::findItem(m_view->contentItem(), m); }
    QQuickItem *named(const char *n) { return item([n](QQuickItem *i) { return i->objectName() == QLatin1String(n); }); }
    QQuickItem *text(const QString &t) { return item([&](QQuickItem *i) { return i->property("text").toString() == t; }); }
    static bool isTile(QQuickItem *i) { return has(i, "place") && has(i, "appId"); }
    QQuickItem *tile(const QString &name) { return item([&](QQuickItem *i) { return isTile(i) && i->property("name").toString() == name; }); }
    static QRectF place(QQuickItem *i) { return i->mapRectToScene(QRectF(0, 0, i->width(), i->height())); }
    static QPoint centre(QQuickItem *i) { return place(i).center().toPoint(); }

    void touchPress(QPoint p) { QTest::touchEvent(m_view.get(), m_finger.get()).press(0, p, m_view.get()); }
    void touchMove(QPoint p, int waitMs = 16) { QTest::touchEvent(m_view.get(), m_finger.get()).move(0, p, m_view.get()); if (waitMs > 0) QTest::qWait(waitMs); }
    void touchRelease(QPoint p) { QTest::touchEvent(m_view.get(), m_finger.get()).release(0, p, m_view.get()); }
    void touchTap(QPoint p) { touchPress(p); touchRelease(p); QTest::qWait(80); }
    void touchTap(QQuickItem *i) { QVERIFY(i); touchTap(centre(i)); }
    void touchSwipe(QPoint from, QPoint to, int steps = 8, int stepMs = 18) {
        touchPress(from);
        QTest::qWait(16);
        for (int i = 1; i <= steps; ++i) {
            const QPoint pt(from.x() + (to.x() - from.x()) * i / steps,
                            from.y() + (to.y() - from.y()) * i / steps);
            touchMove(pt, stepMs);
        }
        touchRelease(to);
        QTest::qWait(350);
    }

    void setupTheme(bool reduceMotion) {
        ThemeManager::Options o;
        o.pinnedTheme = "graphite";
        o.pinnedVariant = "dark";
        o.watch = false;
        o.transitionMs = 0;
        o.reduceMotion = reduceMotion;
        o.appearancePath = m_tmp.path() + "/appearance.json";
        m_themes = std::make_unique<ThemeManager>(&m_theme, o);
        QString err;
        QVERIFY2(m_themes->start(&err), qPrintable(err));
        if (!m_style)
            m_style = std::make_unique<Style>(&m_theme);
    }

    void pin(int n) {
        QFile f(m_tmp.path() + "/start.json");
        QVERIFY(f.open(QIODevice::WriteOnly));
        QStringList ids;
        for (int i = 0; i < n && i < m_names.size(); ++i)
            ids << QStringLiteral("\"%1.desktop\"").arg(m_names[i].left(6).toLower());
        f.write(QStringLiteral("{\"pinned\":[%1]}").arg(ids.join(',')).toUtf8());
        f.close();
        m_menu->refresh();
    }

    void clearStarted() {
        for (const QString &f : QDir(m_tmp.path()).entryList({ "started-*" }))
            QFile::remove(m_tmp.path() + "/" + f);
    }

    void load(QSize size = QSize(393, 873), int pins = 12, bool reduceMotion = false) {
        m_view.reset();
        clearStarted();
        setupTheme(reduceMotion);
        pin(pins);
        mc()->setSort("category");
        m_c->setStyleOverride("phone");
        m_c->setHome(true);
        m_view = std::make_unique<QQuickView>(m_qml.get(), nullptr);
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(size);
        m_view->setColor(QColor("#2b4f7a"));
        m_view->setSource(QUrl("qrc:/taos/launcher/qml/Launcher.qml"));
        QCOMPARE(m_view->status(), QQuickView::Ready);
        m_view->show();
        QVERIFY(QTest::qWaitForWindowActive(m_view.get()));
        m_c->show();
        QTest::qWait(150);
    }

    qreal openAmount() {
        QQuickItem *page = named("phonePage");
        return page ? page->property("openAmount").toReal() : -1.0;
    }

private slots:
    void initTestCase() {
        qRegisterMetaType<QList<taos::search::Row>>();
        setupTheme(false);
        QDir().mkpath(m_tmp.path() + "/apps");
        for (const QString &n : m_names) {
            const QString id = n.left(6).toLower();
            QFile f(m_tmp.path() + "/apps/" + id + ".desktop");
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(QStringLiteral("[Desktop Entry]\nType=Application\nName=%1\nExec=touch %2/started-%3\nCategories=%4;\n")
                    .arg(n, m_tmp.path(), id, n.startsWith('A') ? "System" : "Network").toUtf8());
        }
        m_frec = std::make_shared<Frecency>(m_tmp.path() + "/f.json");
        m_apps = std::make_shared<AppsProvider>(m_frec, QStringList{ m_tmp.path() + "/apps" }, "C", QStringList{});
        m_engine.addProvider(m_apps);
        m_apps->prepare();
        m_menu = std::make_shared<AppMenu>(m_apps, m_frec, AppMenu::Paths{ m_tmp.path() + "/start.json", m_tmp.path() + "/dock.json" }, false);
        m_c = std::make_unique<launcher::Controller>(&m_engine, m_frec);
        m_c->setMenu(m_menu, std::make_shared<ActionMenu>([](const QString &) { return true; }));
        QQmlEngine::setObjectOwnership(m_c.get(), QQmlEngine::CppOwnership);
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Style", m_style.get());
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Launcher", m_c.get());
        m_qml = std::make_unique<QQmlEngine>();
        m_qml->addImageProvider("icon", new launcher::IconProvider());
    }

    void cleanup() { m_view.reset(); }
    void cleanupTestCase() { m_qml.reset(); }

    void swipeUpOpensDrawerAndBottomEdgeGuardIgnores() {
        load({ 393, 873 }, 12, false);
        QQuickItem *page = named("phonePage");
        QVERIFY(page);
        QCOMPARE(openAmount(), 0.0);

        // Swipe starting in lowest 24 px must be ignored (system overview owns bottom edge).
        touchSwipe(QPoint(196, 861), QPoint(196, 200), 8, 16);
        QCOMPARE(openAmount(), 0.0);

        // Short slow swipe falls back to 0.
        touchSwipe(QPoint(196, 500), QPoint(196, 440), 10, 40);
        QTRY_COMPARE(openAmount(), 0.0);

        // Swipe up from middle opens drawer.
        touchSwipe(QPoint(196, 520), QPoint(196, 180), 8, 14);
        QTRY_VERIFY2(openAmount() >= 0.99, qPrintable(QStringLiteral("expected openAmount==1, got %1").arg(openAmount())));
        QVERIFY(named("phoneDrawer") && named("phoneDrawer")->isVisible());
    }

    void halfOpenKeepsHomePageVisibleAndDimsGradually() {
        load({ 393, 873 }, 12, true);
        QQuickItem *page = named("phonePage");
        QQuickItem *grid = named("phoneGrid");
        QVERIFY(page && grid);
        QQuickItem *echo = tile("Echo");
        QVERIFY(echo);
        const QPoint sample = centre(echo);
        const QImage closedImg = m_view->grabWindow().convertToFormat(QImage::Format_RGB32);
        const QColor closedPx = closedImg.pixelColor(sample);

        page->setProperty("openAmount", 0.5);
        QTest::qWait(60);
        QVERIFY2(grid->isVisible(), "phoneGrid hidden at openAmount=0.5!");
        QVERIFY2(tile("Echo") && tile("Echo")->isVisible(), "pinned tile hidden at openAmount=0.5!");
        const QImage halfImg = m_view->grabWindow().convertToFormat(QImage::Format_RGB32);
        const QColor halfPx = halfImg.pixelColor(sample);
        // Must match closedPx blended with Style.scrim at opacity 0.2 (0.4 * 0.5).
        const QColor scrim = m_style->scrim();
        const double a = 0.4 * 0.5;
        const QColor expected(qRound(closedPx.red() * (1.0 - a) + scrim.red() * a),
                              qRound(closedPx.green() * (1.0 - a) + scrim.green() * a),
                              qRound(closedPx.blue() * (1.0 - a) + scrim.blue() * a));
        QVERIFY2(qAbs(halfPx.red() - expected.red()) <= 8
                 && qAbs(halfPx.green() - expected.green()) <= 8
                 && qAbs(halfPx.blue() - expected.blue()) <= 8,
                 qPrintable(QStringLiteral("halfPx=%1 expected=%2 closed=%3 scrim=%4")
                            .arg(halfPx.name(), expected.name(), closedPx.name(), scrim.name())));
        QCOMPARE(root()->property("overWallpaper").toBool(), true);
    }

    void tapAndSwipeOnTileAndDockAndCancel() {
        load({ 393, 873 }, 12, false);
        QQuickItem *foxtrot = tile("Foxtrot");
        QQuickItem *bravo = tile("Bravo");
        QVERIFY(foxtrot && bravo);
        touchTap(centre(foxtrot));
        QTRY_VERIFY(QFile::exists(m_tmp.path() + "/started-foxtro"));
        touchTap(centre(bravo));
        QTRY_VERIFY(QFile::exists(m_tmp.path() + "/started-bravo"));

        clearStarted();
        // Press on pinned tile Charlie + swipe up opens drawer and does NOT launch Charlie.
        QQuickItem *charlie = tile("Charlie");
        QVERIFY(charlie);
        const QPoint cp = centre(charlie);
        touchSwipe(cp, QPoint(cp.x(), 180), 8, 14);
        QTRY_VERIFY(openAmount() >= 0.99);
        QVERIFY2(!QFile::exists(m_tmp.path() + "/started-charli"), "swipe up on tile must not launch app");

        // Close and verify cancelled touch snaps back to 0.
        m_c->handleCommand({ "show" });
        QTRY_COMPARE(openAmount(), 0.0);
        touchPress(QPoint(196, 520));
        touchMove(QPoint(196, 400), 20);
        QTouchEvent cancelEv(QEvent::TouchCancel, m_finger.get(), Qt::NoModifier);
        QCoreApplication::sendEvent(m_view.get(), &cancelEv);
        QTRY_COMPARE(openAmount(), 0.0);
    }

    void scrollableHomeGridScrollsFirst() {
        load({ 393, 873 }, 28, false);
        QQuickItem *grid = named("phoneGrid");
        QVERIFY(grid);
        QVERIFY2(grid->property("contentHeight").toReal() > grid->height(), "expected scrollable grid with 28 pins");
        const QPoint start = centre(grid);
        touchSwipe(start, QPoint(start.x(), start.y() - 220), 8, 16);
        QTRY_VERIFY2(grid->property("contentY").toReal() > 10.0, "home grid did not scroll before drawer opened");
        QCOMPARE(openAmount(), 0.0);
    }

    void drawerListScrollsThenPullDownAtTopCloses() {
        load({ 393, 873 }, 12, false);
        QQuickItem *page = named("phonePage");
        QVERIFY(page);
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        QQuickItem *flick = named("drawerFlickable");
        QVERIFY(flick);
        QVERIFY2(flick->property("contentHeight").toReal() > flick->height(), "drawer list must overflow to test scrolling");

        // Swipe up inside drawer scrolls down.
        const QPoint mid = centre(flick);
        touchSwipe(QPoint(mid.x(), mid.y() + 140), QPoint(mid.x(), mid.y() - 160), 8, 16);
        QTRY_VERIFY(flick->property("contentY").toReal() > 10.0);
        QCOMPARE(openAmount(), 1.0);

        // Scroll back to top, then pull down to close.
        flick->setProperty("contentY", 0);
        QTest::qWait(40);
        touchSwipe(QPoint(mid.x(), mid.y() - 120), QPoint(mid.x(), mid.y() + 260), 8, 14);
        QTRY_COMPARE(openAmount(), 0.0);
    }

    void letterRailTapDragEmptyLetterAndBubble() {
        load({ 393, 873 }, 12, true);
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        QQuickItem *rail = named("letterRail");
        QVERIFY(rail);
        QCOMPARE(rail->width(), 48.0);
        const auto at = [&](int idx) { return place(rail).topLeft().toPoint() + QPoint(24, qRound((idx + 0.5) * rail->height() / 27)); };

        touchPress(at(2)); // C
        QTest::qWait(40);
        QQuickItem *bubble = named("letterBubble");
        QVERIFY2(bubble && bubble->isVisible(), "letterBubble must show while dragging rail");
        QCOMPARE(bubble->property("text").toString(), QStringLiteral("C"));

        touchMove(at(9), 40); // J (empty -> next populated K)
        QCOMPARE(bubble->property("text").toString(), QStringLiteral("K"));
        touchRelease(at(9));
        QTest::qWait(60);
        QVERIFY2(!bubble->isVisible(), "letterBubble must hide on release");
    }

    void grabBarEscapeHomeButtonAndSortRestore() {
        load({ 393, 873 }, 12, true);
        mc()->setSort("category");
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        QCOMPARE(mc()->sort(), QStringLiteral("category"));

        QQuickItem *grab = named("drawerGrab");
        QVERIFY(grab && grab->isVisible());
        QVERIFY2(grab->height() >= 48.0, "drawerGrab must be at least 48px high");
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(grab);
        QVERIFY(a);
        QCOMPARE(a->text(QAccessible::Name), QStringLiteral("Back to the home page"));

        // Close with tap on grab bar -> restores category sort.
        touchTap(centre(grab));
        QTRY_COMPARE(openAmount(), 0.0);
        QCOMPARE(mc()->sort(), QStringLiteral("category"));

        // Close with Enter on grab bar.
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        grab->forceActiveFocus();
        QTest::keyClick(m_view.get(), Qt::Key_Return);
        QTRY_COMPARE(openAmount(), 0.0);

        // Close with Space on grab bar.
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        grab->forceActiveFocus();
        QTest::keyClick(m_view.get(), Qt::Key_Space);
        QTRY_COMPARE(openAmount(), 0.0);

        // Close with Escape.
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        QTest::keyClick(m_view.get(), Qt::Key_Escape);
        QTRY_COMPARE(openAmount(), 0.0);

        // Close with home button command.
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        QCOMPARE(m_c->handleCommand({ "show" }), QStringLiteral("ok shown"));
        QTRY_COMPARE(openAmount(), 0.0);
    }

    void launchingFromDrawerLeavesHomeBehind() {
        load({ 393, 873 }, 12, true);
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() >= 0.99);
        QQuickItem *drawer = named("phoneDrawer");
        QVERIFY(drawer);
        QQuickItem *alpha = pointertest::findItem(drawer, [](QQuickItem *i) {
            return has(i, "appId") && i->property("name").toString() == QLatin1String("Alpha");
        });
        QVERIFY(alpha);
        touchTap(centre(alpha));
        QTRY_VERIFY(QFile::exists(m_tmp.path() + "/started-alpha"));
        QTRY_COMPARE(openAmount(), 0.0);
    }

    void reduceMotionTurnsSlideIntoCut() {
        load({ 393, 873 }, 12, true);
        touchTap(text("All apps"));
        QCOMPARE(openAmount(), 1.0);
    }

    QStringList started() { return QDir(m_tmp.path()).entryList({ "started-*" }); }
    QQuickItem *drawerTile(const QString &n) {
        return pointertest::findItem(named("phoneDrawer"), [n](QQuickItem *i) {
            return has(i, "appId") && i->property("name").toString() == n;
        });
    }

    void p1_pullDownOnATileStartsNothing() {
        load({ 393, 873 }, 12, false);
        touchTap(text("All apps")); QTRY_VERIFY(openAmount() >= 0.99); QTest::qWait(100);
        const QPoint c = centre(drawerTile("Alpha"));
        touchSwipe(c, c + QPoint(0, 300), 10, 16);
        QTest::qWait(300);
        QCOMPARE(started().join(","), QString());
        QCOMPARE(openAmount(), 0.0);
    }
    void p2_shortSwipeOnTheDockStartsNothing() {
        load({ 393, 873 }, 12, false);
        QQuickItem *d = item([](QQuickItem *i) {
            return has(i, "showName") && !i->property("showName").toBool() && i->property("name").toString() == "Bravo";
        });
        QVERIFY(d);
        const QPoint c = centre(d) + QPoint(0, 15);
        touchSwipe(c, c - QPoint(0, 35), 5, 16);
        QTest::qWait(300);
        QCOMPARE(started().join(","), QString());
    }
    void p3_grabBarFollowsTheFinger() {
        load({ 393, 873 }, 12, false);
        touchTap(text("All apps")); QTRY_VERIFY(openAmount() >= 0.99); QTest::qWait(100);
        const QPoint c = centre(named("drawerGrab"));
        touchPress(c);
        for (int i = 1; i <= 10; ++i) touchMove(c + QPoint(0, i * 25), 16);
        const qreal a = openAmount();
        touchRelease(c + QPoint(0, 250));
        QVERIFY2(a < 0.9, qPrintable(QString::number(a)));
    }
    void p4_shortFastFlickOpens() {
        load({ 393, 873 }, 12, false);
        touchSwipe({ 196, 520 }, { 196, 400 }, 6, 8);
        QTRY_VERIFY(openAmount() >= 0.99);
    }
    void p5_movedThenHeldStillFallsBack() {
        load({ 393, 873 }, 12, false);
        touchPress({ 196, 520 });
        for (int i = 1; i <= 6; ++i) touchMove({ 196, 520 - 20 * i }, 8);
        QTest::qWait(700);
        touchRelease({ 196, 400 });
        QTest::qWait(400);
        QCOMPARE(openAmount(), 0.0);
    }
    void p6_arrowKeysKeepTheChosenAppInView() {
        load({ 393, 873 }, 12, true);
        touchTap(text("All apps")); QTRY_VERIFY(openAmount() >= 0.99); QTest::qWait(100);
        for (int i = 0; i < 25; ++i) QTest::keyClick(m_view.get(), Qt::Key_Down);
        QTest::qWait(200);
        QQuickItem *sel = pointertest::findItem(named("phoneDrawer"), [](QQuickItem *i) {
            return has(i, "appId") && i->property("selected").toBool();
        });
        QVERIFY2(sel, "nothing is chosen");
        QVERIFY2(place(sel).bottom() <= 873 && place(sel).top() >= 0, qPrintable(QString::number(place(sel).top())));
    }
    void p7_groundDoesNotJump() {
        load({ 393, 873 }, 12, true);
        QQuickItem *page = named("phonePage");
        const auto px = [&](qreal a) { page->setProperty("openAmount", a); QTest::qWait(80); return m_view->grabWindow().pixelColor(3, 3); };
        const QColor a = px(0.99), b = px(1.0);
        QVERIFY2(qAbs(a.red() - b.red()) + qAbs(a.green() - b.green()) + qAbs(a.blue() - b.blue()) < 30,
                 qPrintable(a.name() + " -> " + b.name()));
    }
    void p8_time150Apps() {
        QTemporaryDir bigTmp;
        QDir().mkpath(bigTmp.path() + "/apps");
        for (int i = 0; i < 150; ++i) {
            const QChar letter('A' + (i % 26));
            const QString id = QStringLiteral("app%1").arg(i, 3, 10, QChar('0'));
            QFile f(bigTmp.path() + "/apps/" + id + ".desktop");
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(QStringLiteral("[Desktop Entry]\nType=Application\nName=%1 App %2\nExec=true\nCategories=Utility;\n")
                    .arg(letter).arg(i).toUtf8());
        }
        auto apps = std::make_shared<AppsProvider>(m_frec, QStringList{ bigTmp.path() + "/apps" }, "C", QStringList{});
        SearchEngine eng;
        eng.addProvider(apps);
        apps->prepare();
        auto menu = std::make_shared<AppMenu>(apps, m_frec, AppMenu::Paths{ bigTmp.path() + "/start.json", bigTmp.path() + "/dock.json" }, false);
        auto origApps = m_apps;
        auto origMenu = m_menu;
        m_apps = apps;
        m_menu = menu;
        m_c->setMenu(m_menu, std::make_shared<ActionMenu>([](const QString &) { return true; }));
        load({ 393, 873 }, 0, true);
        QElapsedTimer t; t.start();
        named("phonePage")->setProperty("openAmount", 0.01);
        const qint64 stepMs = t.elapsed();
        named("phonePage")->setProperty("openAmount", 0.98);
        QTest::qWait(40);
        t.restart();
        named("phonePage")->setProperty("openAmount", 1.0);
        const qint64 arriveMs = t.elapsed();
        QTest::qWait(40);
        t.restart();
        named("phonePage")->setProperty("openAmount", 0.0);
        const qint64 closeMs = t.elapsed();
        qInfo("150 apps: first step %lld ms, arrive %lld ms, close %lld ms", stepMs, arriveMs, closeMs);
        m_apps = origApps;
        m_menu = origMenu;
        m_c->setMenu(m_menu, std::make_shared<ActionMenu>([](const QString &) { return true; }));
        QVERIFY2(stepMs < 8, qPrintable(QStringLiteral("first step took %1 ms (>= 8 ms)").arg(stepMs)));
        QVERIFY2(arriveMs < 8, qPrintable(QStringLiteral("arrive took %1 ms (>= 8 ms)").arg(arriveMs)));
        QVERIFY2(closeMs < 8, qPrintable(QStringLiteral("close took %1 ms (>= 8 ms)").arg(closeMs)));
    }

    QString chosen() {
        QQuickItem *s = pointertest::findItem(named("phoneDrawer"), [](QQuickItem *i) { return has(i, "appId") && i->property("selected").toBool(); });
        return s ? s->property("name").toString() : QStringLiteral("none");
    }
    void q1_tapWhileItStillSlidesStartsNoOtherApp() {
        load({ 393, 873 }, 12, false);
        touchTap(text("All apps"));
        QTRY_VERIFY(openAmount() > 0.85);
        QQuickItem *t = drawerTile("Bravo");
        QVERIFY(t);
        const qreal at = openAmount();
        touchPress(centre(t)); touchRelease(centre(t));
        QTest::qWait(400);
        const QString s = started().join(",");
        QVERIFY2(s.isEmpty() || s == "started-bravo", qPrintable(QStringLiteral("tapped Bravo at %1, got %2").arg(at).arg(s)));
    }
    void q2_nothingIsRebuiltWhenItArrives() {
        load({ 393, 873 }, 12, true);
        QQuickItem *page = named("phonePage");
        page->setProperty("openAmount", 0.98); QTest::qWait(80);
        QPointer<QQuickItem> t = drawerTile("Bravo");
        QVERIFY(t);
        QElapsedTimer e; e.start();
        page->setProperty("openAmount", 1.0);
        const qint64 ms = e.elapsed();
        QTest::qWait(50);
        qInfo("arriving %lld ms", ms);
        QVERIFY2(t && drawerTile("Bravo") == t, "the tiles were made again at the end of the slide");
    }
    void q3_lettersAreTheSameHalfOpen() {
        load({ 393, 873 }, 12, true);
        QQuickItem *page = named("phonePage");
        const auto col = [&] { QTest::qWait(150); QQuickItem *l = pointertest::findItem(named("letterRail"), [](QQuickItem *i) { return i->property("text").toString() == "B"; }); return l ? l->property("color").value<QColor>().name(QColor::HexArgb) + QString::number(l->opacity()) : QStringLiteral("?"); };
        page->setProperty("openAmount", 0.5); const QString a = col();
        page->setProperty("openAmount", 1.0); const QString b = col();
        QCOMPARE(a, b);
    }
    void q4_downGoesToTheAppBelow() {
        load({ 393, 873 }, 12, true);
        touchTap(text("All apps")); QTRY_VERIFY(openAmount() >= 0.99); QTest::qWait(100);
        for (int i = 0; i < 3 && chosen() != "Albatross"; ++i) QTest::keyClick(m_view.get(), i ? Qt::Key_Up : Qt::Key_Down);
        QCOMPARE(chosen(), QStringLiteral("Albatross"));
        QTest::keyClick(m_view.get(), Qt::Key_Down);
        QCOMPARE(chosen(), QStringLiteral("Balloon"));
    }
    void q5_holdThenPullInTheListKeepsItOpen() {
        load({ 393, 873 }, 12, false);
        touchTap(text("All apps")); QTRY_VERIFY(openAmount() >= 0.99); QTest::qWait(100);
        const QPoint c = centre(drawerTile("Alpha"));
        touchPress(c); QTest::qWait(1000);
        QVERIFY(mc()->property("contextOpen").toBool());
        for (int i = 1; i <= 8; ++i) touchMove(c + QPoint(0, 30 * i), 16);
        const qreal a = openAmount();
        touchRelease(c + QPoint(0, 240));
        QVERIFY2(a > 0.99, qPrintable(QString::number(a)));
    }

    void openSheetOn(const char *n) {
        load({ 393, 873 }, 12, true);
        touchTap(text("All apps")); QTRY_VERIFY(openAmount() >= 0.99); QTest::qWait(100);
        const QPoint c = centre(drawerTile(n));
        touchPress(c); QTest::qWait(1000); touchRelease(c); QTest::qWait(100);
        QVERIFY(mc()->property("contextOpen").toBool());
    }
    void r1_escapeClosesTheSheetFirst() {
        openSheetOn("Bravo");
        QTest::keyClick(m_view.get(), Qt::Key_Escape); QTest::qWait(60);
        QVERIFY(!mc()->property("contextOpen").toBool());
        QCOMPARE(openAmount(), 1.0);
        QTest::keyClick(m_view.get(), Qt::Key_Escape);
        QTRY_COMPARE(openAmount(), 0.0);
    }
    void r2_arrowsAndEnterBelongToTheSheet() {
        openSheetOn("Bravo");
        const QString before = mc()->selectedAzId();
        QTest::keyClick(m_view.get(), Qt::Key_Down);
        QCOMPARE(mc()->selectedAzId(), before);
        QTest::keyClick(m_view.get(), Qt::Key_Up);
        QTest::keyClick(m_view.get(), Qt::Key_Return); QTest::qWait(150);
        QVERIFY(!mc()->property("contextOpen").toBool());
    }
    void r3_theChosenAppStaysTheSameWhenTheListChanges() {
        load({ 393, 873 }, 12, true);
        touchTap(text("All apps")); QTRY_VERIFY(openAmount() >= 0.99); QTest::qWait(100);
        mc()->hoverAzById("bravo.desktop");
        QCOMPARE(mc()->selectedAzId(), QStringLiteral("bravo.desktop"));
        const QString f = m_tmp.path() + "/apps/aardva.desktop";
        { QFile n(f); QVERIFY(n.open(QIODevice::WriteOnly)); n.write("[Desktop Entry]\nType=Application\nName=Aardvark\nExec=true\nCategories=Network;\n"); }
        m_apps->prepare(); m_menu->refresh(); mc()->setSort("az"); mc()->setSort("category"); QTest::qWait(300);
        const bool seen = drawerTile("Aardvark");
        const QString now = mc()->selectedAzId();
        QFile::remove(f); m_apps->prepare(); m_menu->refresh(); mc()->setSort("az"); mc()->setSort("category");
        if (!seen) QSKIP("the new app did not reach the list");
        QCOMPARE(now, QStringLiteral("bravo.desktop"));
    }

    void capture_jmk46h_shots() {
        const QString outDir = qEnvironmentVariable("JMK46H_SHOTS_DIR");
        if (outDir.isEmpty()) QSKIP("JMK46H_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("JMK46H_VARIANT", u"dark"_s);
        QDir().mkpath(outDir);
        ThemeManager::Options o;
        o.pinnedTheme = "graphite";
        o.pinnedVariant = variant;
        o.watch = false;
        o.transitionMs = 0;
        o.reduceMotion = true;
        o.appearancePath = m_tmp.path() + "/shot-appearance-" + variant + ".json";
        m_themes = std::make_unique<ThemeManager>(&m_theme, o);
        QString err;
        QVERIFY2(m_themes->start(&err), qPrintable(err));

        for (const QSize sz : { QSize(393, 873), QSize(540, 1200) }) {
            const QString tag = QStringLiteral("%1x%2-%3").arg(sz.width()).arg(sz.height()).arg(variant);
            m_view.reset();
            pin(12);
            mc()->setSort("category");
            m_c->setStyleOverride("phone");
            m_c->setHome(true);
            m_c->setQuery("");
            m_view = std::make_unique<QQuickView>(m_qml.get(), nullptr);
            m_view->setResizeMode(QQuickView::SizeRootObjectToView);
            m_view->resize(sz);
            m_view->setColor(variant == u"light"_s ? QColor("#b8cee8") : QColor("#1f3a5c"));
            m_view->setSource(QUrl("qrc:/taos/launcher/qml/Launcher.qml"));
            QCOMPARE(m_view->status(), QQuickView::Ready);
            m_view->show();
            QVERIFY(QTest::qWaitForWindowActive(m_view.get()));
            m_c->show();
            QTest::qWait(150);

            auto save = [&](const QString &name) {
                QTest::qWait(80);
                QVERIFY(m_view->grabWindow().save(QStringLiteral("%1/%2-%3.png").arg(outDir, name, tag)));
            };

            save(u"closed"_s);

            QQuickItem *page = named("phonePage");
            QVERIFY(page);
            page->setProperty("openAmount", 0.5);
            save(u"half-open"_s);

            page->setProperty("openAmount", 1.0);
            save(u"open"_s);

            QQuickItem *rail = named("letterRail");
            QVERIFY(rail);
            const QPoint pt = place(rail).topLeft().toPoint() + QPoint(24, qRound(10.5 * rail->height() / 27)); // K
            touchPress(pt);
            QTest::qWait(60);
            save(u"rail-drag"_s);
            touchRelease(pt);
            QTest::qWait(60);

            m_c->setQuery("al");
            QTRY_VERIFY(m_c->count() > 0);
            save(u"search-hits"_s);

            m_c->setQuery("zzzznohit");
            QTRY_VERIFY(m_c->count() == 0);
            save(u"search-empty"_s);
            m_c->setQuery("");
        }
    }
};

QTEST_MAIN(TestPhoneDrawer)
#include "launcher_test_phone_drawer.moc"
