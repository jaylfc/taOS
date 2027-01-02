// SPDX-License-Identifier: AGPL-3.0-or-later
// The phone's home screen in the real Launcher.qml: what stands where, what a finger does, and that it can be read on
// any wallpaper.
#include <QAccessible>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>
#include <cmath>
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

using namespace taos;
using namespace taos::search;
using pointertest::has;

class TestPhoneHome : public QObject {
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
    const QStringList m_names{ "Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Kilo", "Lima", "Mike",
                               "November", "Oscar", "Papa", "Romeo", "Sierra", "Tango", "Uniform", "A name that is far too long for one tile" };

    auto *mc() { return m_c->menuController(); }
    QQuickItem *root() { return m_view->rootObject(); }
    QQuickItem *item(const std::function<bool(QQuickItem *)> &m) { return pointertest::findItem(m_view->contentItem(), m); }
    QQuickItem *named(const char *n) { return item([n](QQuickItem *i) { return i->objectName() == QLatin1String(n); }); }
    QQuickItem *text(const QString &t) { return item([&](QQuickItem *i) { return i->property("text").toString() == t; }); }
    static bool isTile(QQuickItem *i) { return has(i, "place") && has(i, "appId"); }
    QQuickItem *tile(const QString &name) { return item([&](QQuickItem *i) { return isTile(i) && i->property("name").toString() == name; }); }
    static QRectF place(QQuickItem *i) { return i->mapRectToScene(QRectF(0, 0, i->width(), i->height())); }
    static QPoint centre(QQuickItem *i) { return place(i).center().toPoint(); }
    // a finger, not a pointer: a pointer also hovers
    void press(QPoint p) { QTest::touchEvent(m_view.get(), m_finger.get()).press(0, p); }
    void drag(QPoint p) { QTest::touchEvent(m_view.get(), m_finger.get()).move(0, p); QTest::qWait(30); }
    void lift(QPoint p) { QTest::touchEvent(m_view.get(), m_finger.get()).release(0, p); }
    void tapAt(QPoint p) { press(p); lift(p); QTest::qWait(60); }
    void tap(QQuickItem *i) { QVERIFY(i); tapAt(centre(i)); }
    void all(QQuickItem *at, QList<QQuickItem *> *out) {
        if (!at->isVisible()) return;
        *out << at;
        for (QQuickItem *c : at->childItems()) all(c, out);
    }
    QStringList tiles(const char *in) {
        QList<QQuickItem *> l;
        if (QQuickItem *at = named(in)) all(at, &l);
        QStringList out;
        for (QQuickItem *i : std::as_const(l)) if (isTile(i)) out << i->property("name").toString();
        return out;
    }
    void pin(int n) {
        QFile f(m_tmp.path() + "/start.json");
        QVERIFY(f.open(QIODevice::WriteOnly));
        QStringList ids;
        for (const QString &name : m_names.mid(m_names.size() - 1) + m_names.mid(0, m_names.size() - 1)) ids << QStringLiteral("\"%1.desktop\"").arg(name.left(4).trimmed());
        ids.move(0, 6);
        f.write(QStringLiteral("{\"pinned\":[%1]}").arg(ids.mid(0, n).join(',')).toUtf8());
        f.close();
        m_menu->refresh();
    }
    void load(QSize size, int pins = 19, const QString &style = QStringLiteral("phone")) {
        m_view.reset();
        pin(pins);
        m_c->setStyleOverride(style);
        m_c->setHome(true);
        m_view = std::make_unique<QQuickView>(m_qml.get(), nullptr);
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(size);
        m_view->setSource(QUrl("qrc:/taos/launcher/qml/Launcher.qml"));
        QCOMPARE(m_view->status(), QQuickView::Ready);
        m_view->show();
        QVERIFY(QTest::qWaitForWindowActive(m_view.get()));
        m_c->show();
        QTest::qWait(150);
    }
    bool atHome(QString *why) {
        QQuickItem *grid = named("phoneGrid"), *field = item([](QQuickItem *i) { return has(i, "selectByMouse"); });
        *why = !grid || !named("phoneDock") ? "the page is not there" : grid->property("contentY").toReal() != 0 ? "not at the top"
             : !m_c->query().isEmpty() || !field->property("text").toString().isEmpty() ? "the search has text" : field->hasActiveFocus() ? "the search has the focus"
             : mc()->contextOpen() || mc()->infoOpen() ? "a menu is open" : !m_c->isOpen() || !m_view->isVisible() ? "the page is closed" : "";
        return why->isEmpty();
    }
    // everything a finger can press that is smaller than it
    QStringList small() {
        QList<QQuickItem *> l;
        all(m_view->contentItem(), &l);
        QStringList out;
        for (QQuickItem *i : std::as_const(l)) {
            QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i);
            if (!a || i->width() <= 0) continue;
            static const QSet<QAccessible::Role> press{ QAccessible::Button, QAccessible::ListItem, QAccessible::RadioButton, QAccessible::MenuItem,
                                                        QAccessible::EditableText, QAccessible::Slider };
            if (press.contains(a->role()) && (i->width() < 48 || i->height() < 48))
                out << QStringLiteral("%1 %2x%3").arg(a->text(QAccessible::Name)).arg(i->width()).arg(i->height());
        }
        return out;
    }
    static double light(const QColor &c) {
        const auto f = [](double v) { return v <= 0.03928 ? v / 12.92 : std::pow((v + 0.055) / 1.055, 2.4); };
        return 0.2126 * f(c.redF()) + 0.7152 * f(c.greenF()) + 0.0722 * f(c.blueF());
    }
    static double contrast(const QColor &a, const QColor &b) { const double x = light(a), y = light(b); return (qMax(x, y) + 0.05) / (qMin(x, y) + 0.05); }
    // the colour round a text and the colour of its strokes, both taken from the picture
    double contrastOf(const QImage &img, QQuickItem *t) {
        const QRect r = place(t).toRect().intersected(img.rect());
        QHash<QRgb, int> n;
        for (int y = r.top(); y <= r.bottom(); ++y) for (int x = r.left(); x <= r.right(); ++x) ++n[img.pixel(x, y)];
        QRgb ground = 0;
        for (auto i = n.cbegin(); i != n.cend(); ++i) if (i.value() > n.value(ground)) ground = i.key();
        double best = 1;
        for (auto i = n.cbegin(); i != n.cend(); ++i) best = qMax(best, contrast(QColor(i.key()), QColor(ground)));
        return best;
    }

private slots:
    void initTestCase() {
        qRegisterMetaType<QList<taos::search::Row>>();
        ThemeManager::Options o;
        o.pinnedTheme = "graphite";
        o.pinnedVariant = "dark";
        o.watch = false;
        o.transitionMs = 0;
        o.reduceMotion = true;
        o.appearancePath = m_tmp.path() + "/appearance.json";
        m_themes = std::make_unique<ThemeManager>(&m_theme, o);
        QString err;
        QVERIFY2(m_themes->start(&err), qPrintable(err));
        m_style = std::make_unique<Style>(&m_theme);
        QDir().mkpath(m_tmp.path() + "/apps");
        for (const QString &n : m_names) {
            QFile f(m_tmp.path() + "/apps/" + n.left(4).trimmed() + ".desktop");
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(QStringLiteral("[Desktop Entry]\nType=Application\nName=%1\nExec=touch %2/started-%3\nCategories=Network;\n").arg(n, m_tmp.path(), n.left(4).trimmed()).toUtf8());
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
    void cleanup() { m_view.reset(); qunsetenv("TAOS_KWIN_PROFILE"); }
    void cleanupTestCase() { m_qml.reset(); }

    void whatStandsWhere_data() {
        QTest::addColumn<QSize>("size");
        QTest::newRow("540") << QSize(540, 1136);
        QTest::newRow("360") << QSize(360, 736);
        QTest::newRow("turned") << QSize(1200, 476);
    }
    void whatStandsWhere() {
        QFETCH(QSize, size);
        load(size);
        QQuickItem *grid = named("phoneGrid"), *dock = named("phoneDock"), *handle = item([](QQuickItem *i) { return has(i, "text") && has(i, "implicitWidth") && i->property("text").toString() == "All apps" && i->height() >= 48; });
        QVERIFY(grid && dock && handle);
        QCOMPARE(tiles("phoneDock"), m_names.mid(0, 4));
        QCOMPARE(tiles("phoneGrid").mid(0, 3), QStringList({ "Echo", "Foxtrot", m_names.last() }));
        QSet<int> columns;
        QList<QQuickItem *> l;
        all(grid, &l);
        for (QQuickItem *i : std::as_const(l)) if (isTile(i)) columns << qRound(place(i).x());
        QCOMPARE(columns.size(), 4);
        // from top to bottom, inside the screen, nothing over anything else
        const QRectF field = place(item([](QQuickItem *i) { return has(i, "selectByMouse"); })), g = place(grid), h = place(handle), d = place(dock);
        QCOMPARE(field.height(), 48.0);
        QVERIFY2(field.bottom() < g.top() && g.bottom() < h.top() && h.bottom() < d.top() && d.bottom() < size.height(), "the parts overlap");
        QVERIFY2(g.height() >= 116, "not even one row of apps fits");
        QVERIFY(d.left() > 0 && d.right() < size.width() && g.left() > 0 && g.right() < size.width());
        QVERIFY(!item([](QQuickItem *i) { return i->property("modelData").toString() == "power"; }));   // no footer
        QString why;
        QVERIFY2(atHome(&why), qPrintable(why));
    }
    void aLongNameStaysOnOneLine() {
        load({ 360, 736 });
        QQuickItem *t = text(m_names.last()), *s = text("Echo");
        QVERIFY(t && s);
        QCOMPARE(t->height(), s->height());
        QVERIFY(t->property("truncated").toBool());
    }
    void theDockFollowsThePins() {
        load({ 540, 1136 }, 2);
        QCOMPARE(tiles("phoneDock"), m_names.mid(0, 2));
        QCOMPARE(tiles("phoneGrid"), QStringList());
        QVERIFY(text("Press and hold an app to add it to the home screen"));
        QCOMPARE(tile("Bravo")->width(), (named("phoneDock")->width() - 12) / 4);   // an empty place stays empty
        for (const char *id : { "Echo.desktop", "Golf.desktop", "Hote.desktop" }) QVERIFY(m_menu->pin(id));
        QTRY_COMPARE(tiles("phoneGrid"), QStringList{ "Hotel" });
        QVERIFY(!text("Press and hold an app to add it to the home screen"));
        QVERIFY(m_menu->movePinned("Hote.desktop", 0));
        QTRY_COMPARE(tiles("phoneDock"), QStringList({ "Hotel", "Alpha", "Bravo", "Echo" }));
        QCOMPARE(tiles("phoneGrid"), QStringList{ "Golf" });
        QVERIFY(m_menu->unpin("Alph.desktop"));
        QTRY_COMPARE(tiles("phoneDock"), QStringList({ "Hotel", "Bravo", "Echo", "Golf" }));
    }
    void aTapStartsTheAppUnderTheFinger() {
        load({ 540, 1136 });
        for (const char *n : { "Foxtrot", "Charlie" }) {
            tap(tile(n));
            QTRY_VERIFY2(QFile::exists(m_tmp.path() + "/started-" + QString(n).left(4)), n);
        }
        QCOMPARE(QDir(m_tmp.path()).entryList({ "started-*" }).size(), 2);
    }
    void pressAndHoldOpensTheMenuOfThatApp_data() {
        QTest::addColumn<QString>("app");
        QTest::newRow("dock") << "Bravo";
        QTest::newRow("grid") << "Foxtrot";
    }
    void pressAndHoldOpensTheMenuOfThatApp() {
        QFETCH(QString, app);
        load({ 540, 1136 });
        const QPoint p = centre(tile(app));
        press(p);
        QTRY_VERIFY(mc()->contextOpen());
        lift(p);
        QCOMPARE(mc()->contextTitle(), app);
        QVERIFY(mc()->contextLabels().contains("Remove from home screen"));
        QVERIFY(!mc()->contextLabels().join(" ").contains("menu"));
        QCOMPARE(small().join("; "), QString());
    }
    void nothingIsTooSmallForAFinger() {
        load({ 360, 736 });
        QCOMPARE(small().join("; "), QString());
        tap(text("All apps"));
        QVERIFY(named("drawerGrab") && named("letterRail") && !named("phoneDock"));
        QCOMPARE(small().join("; "), QString());
        m_c->show();
        m_c->setQuery(">");
        QTRY_VERIFY(mc()->actionsMode() && text("Actions"));
        QCOMPARE(small().join("; "), QString());
        m_c->setQuery("al");
        QTRY_VERIFY(m_c->count() > 0);
        QCOMPARE(small().join("; "), QString());
    }
    void theLetterRailJumps() {
        load({ 540, 560 });
        tap(text("All apps"));
        QQuickItem *rail = named("letterRail");
        QVERIFY(rail);
        const auto top = [&] { QList<QQuickItem *> l; all(m_view->contentItem(), &l);
            for (QQuickItem *i : std::as_const(l)) if (has(i, "firstInSection") && has(i, "section") && qAbs(place(i).top() - place(rail).top()) < 2) return i->property("section").toString();
            return QString(); };
        const auto at = [&](int letter) { return place(rail).topLeft().toPoint() + QPoint(24, qRound((letter + 0.5) * rail->height() / 27)); };
        QCOMPARE(top(), "A");
        press(at(2));
        QTRY_COMPARE(top(), "C");
        drag(at(5));                  // dragged on
        QTRY_COMPARE(top(), "F");
        lift(at(5));
        tapAt(at(9));   // no app begins with J: the next one is K
        QTRY_COMPARE(top(), "K");
        QCOMPARE(mc()->rowForLetter("#"), mc()->rowForLetter("U"));    // nothing after U
        QVERIFY(!mc()->hasLetter("J") && mc()->hasLetter("K"));
        QCOMPARE(mc()->zone(), QString());                             // a jump chooses no app
    }
    void theHomeButtonAlwaysEndsHere_data() {
        QTest::addColumn<int>("from");
        QTest::newRow("scrolled down") << 0;
        QTest::newRow("all apps") << 1;
        QTest::newRow("search") << 2;
        QTest::newRow("a menu") << 3;
        QTest::newRow("actions") << 4;
    }
    void theHomeButtonAlwaysEndsHere() {
        QFETCH(int, from);
        load({ 360, 736 });
        QString why;
        QVERIFY2(atHome(&why), qPrintable(why));
        QQuickItem *field = item([](QQuickItem *i) { return has(i, "selectByMouse"); });
        if (from == 0) named("phoneGrid")->setProperty("contentY", 90);
        if (from == 1) tap(text("All apps"));
        if (from == 2 || from == 4) {
            tap(field);
            QVERIFY(field->hasActiveFocus());
            QTest::keyClick(m_view.get(), from == 2 ? 'g' : '>');
            QTest::qWait(100);
        }
        if (from == 3) mc()->openContextFor("pinned", 5);
        QVERIFY(!atHome(&why));
        QCOMPARE(m_c->handleCommand({ "show" }), "ok shown");          // what taos-home sends
        QTest::qWait(100);
        QVERIFY2(atHome(&why), qPrintable(why));
    }
    void nothingOnThePageClosesIt() {
        load({ 540, 1136 }, 6);
        const QPoint beside(270, qRound(place(named("phoneGrid")).bottom()) + 60);   // bare wallpaper
        tapAt(beside);
        QString why;
        QVERIFY2(atHome(&why), qPrintable(why));
        QTest::keyClick(m_view.get(), Qt::Key_Escape);
        QVERIFY2(atHome(&why), qPrintable(why));
        QCOMPARE(m_c->handleCommand({ "hide" }), "ok hidden");
        QTest::qWait(60);
        QVERIFY2(atHome(&why), qPrintable(why));
        tap(text("All apps"));
        tap(named("drawerGrab"));
        QVERIFY2(atHome(&why), qPrintable(why));
    }
    void anAppOnAnotherMachineSaysSoAndMovesNoIcon() {
        load({ 540, 1136 });
        auto *pinned = qobject_cast<launcher::AppListModel *>(mc()->pinnedModel());
        QList<MenuApp> apps;
        for (int i = 0; i < pinned->count(); ++i) apps << *pinned->at(i);
        const auto iconY = [&](const QString &n) { return place(pointertest::findItem(tile(n), [](QQuickItem *i) { return has(i, "hasIcon") && !has(i, "appId"); })).y(); };
        const qreal dockY = iconY("Alpha"), gridY = iconY("Echo");
        for (int i : { 1, 5 }) { apps[i].locationLabel = "on studio"; apps[i].locationKind = LocationKind::Remote; }
        pinned->setApps(apps);
        QTest::qWait(60);
        for (const char *n : { "Bravo", "Foxtrot" }) {
            QQuickItem *t = tile(n), *l = pointertest::findItem(t, [](QQuickItem *i) { return i->property("text").toString() == "on studio"; });
            QVERIFY2(l, n);
            QVERIFY2(l->height() >= l->property("contentHeight").toReal() && place(l).bottom() <= place(t).bottom(), "the label is cut off");
        }
        for (const char *n : { "Alpha", "Bravo" }) QCOMPARE(iconY(n), dockY);
        for (const char *n : { "Echo", "Foxtrot" }) QCOMPARE(iconY(n), gridY);
    }
    void thePhoneSessionDecidesNotTheWidth() {
        load({ 1200, 476 }, 6, QString());
        QVERIFY(!root()->property("phone").toBool());                  // a wide window elsewhere stays the desktop's
        qputenv("TAOS_KWIN_PROFILE", "mobile");
        load({ 1200, 476 }, 6, QString());
        QVERIFY(root()->property("phone").toBool() && named("phoneDock"));
    }
    void readableOnAnyWallpaper_data() {
        QTest::addColumn<QString>("theme");
        QTest::addColumn<QString>("variant");
        QTest::addColumn<QColor>("wallpaper");
        for (const char *t : { "graphite", "taos" }) for (const char *v : { "dark", "light" }) for (const char *w : { "black", "white" })
            QTest::addRow("%s %s on %s", t, v, w) << t << v << QColor(w);
    }
    void readableOnAnyWallpaper() {
        QFETCH(QString, theme); QFETCH(QString, variant); QFETCH(QColor, wallpaper);
        ThemeManager::Options o;
        o.pinnedTheme = theme; o.pinnedVariant = variant; o.watch = false; o.transitionMs = 0; o.reduceMotion = true;
        o.appearancePath = m_tmp.path() + "/other.json";
        m_themes = std::make_unique<ThemeManager>(&m_theme, o);
        QString err;
        if (!m_themes->start(&err)) QSKIP(qPrintable(err));
        load({ 540, 1136 }, 8);
        m_view->setColor(wallpaper);
        QTest::qWait(60);
        const QImage img = m_view->grabWindow().convertToFormat(QImage::Format_RGB32);
        QCOMPARE(QColor(img.pixel(270, qRound(place(named("phoneGrid")).bottom()) + 60)), wallpaper);   // the wallpaper shows
        for (const char *t : { "Echo", "Golf", "All apps", "Search or ask taOS" }) {
            QVERIFY2(text(t), t);
            const double c = contrastOf(img, text(t));
            QVERIFY2(c >= 4.5, qPrintable(QStringLiteral("%1: %2").arg(t).arg(c)));
        }
        tap(text("All apps"));
        const QImage list = m_view->grabWindow().convertToFormat(QImage::Format_RGB32);
        QVERIFY2(QColor(list.pixel(2, 600)) != wallpaper, "the list has no ground of its own");
        QVERIFY(contrastOf(list, text("Alpha")) >= 4.5);
    }
};

QTEST_MAIN(TestPhoneHome)
#include "launcher_test_phone_home.moc"
