// SPDX-License-Identifier: AGPL-3.0-or-later
// The real BarMenus.qml and AppMenuPopup.qml: folding, the keyboard, moving between menus, one press.
#include <QtTest>
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <memory>

#include "appmenu_rig.h"
#include "audio.h"
#include "bluezclient.h"
#include "fakeaudio.h"
#include "menuhost.h"
#include "nmclient.h"
#include "theme.h"
#include "thememanager.h"

namespace {
QQuickItem *find(QQuickItem *at, const QString &name) {
    if (at->objectName() == name && at->isVisible()) return at;
    for (QQuickItem *c : at->childItems())
        if (QQuickItem *f = find(c, name)) return f;
    return nullptr;
}
}  // namespace

class TestBarMenus : public QObject {
    Q_OBJECT
    std::unique_ptr<Rig> r;
    std::unique_ptr<FakeDBusMenuServer> app;
    QQmlEngine engine;  // one: the registered singletons belong to it
    std::unique_ptr<QQuickView> view;
    Theme theme;
    std::unique_ptr<MenuHost> host;

    void load(const char *file, const QVariantMap &props = {}) {
        view = std::make_unique<QQuickView>(&engine, nullptr);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(1280, 800);
        view->setInitialProperties(props);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/") + QLatin1String(file)));
        QCOMPARE(view->status(), QQuickView::Ready);
        view->show();
        view->requestActivate();
        QVERIFY(QTest::qWaitForWindowExposed(view.get()));
    }
    void openPopup(int index) {
        const QVariantList titles{QVariantMap{{"index", -1}, {"x", 40}, {"width", 80}},
                                  QVariantMap{{"index", 0}, {"x", 120}, {"width", 50}},
                                  QVariantMap{{"index", 1}, {"x", 170}, {"width", 50}}};
        host->openApp(QStringLiteral("x"), titles, index, 2);
        load("AppMenuPopup.qml");
    }
    QQuickItem *item(const char *name) { return find(view->rootObject(), QLatin1String(name)); }
    int current() { return view->rootObject()->property("current").toInt(); }

private slots:
    void initTestCase() {
        static NmClient nm{QDBusConnection(QStringLiteral("none"))};
        static BluezClient bt{QDBusConnection(QStringLiteral("none"))};
        static FakeAudioBackend backend;
        static Audio audio(&backend);
        host = std::make_unique<MenuHost>(&nm, &bt, &audio);
        static ThemeManager::Options opts;
        opts.reduceMotion = true;
        static ThemeManager themes(&theme, opts);
        QString err;
        QVERIFY2(themes.start(&err), qPrintable(err));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", host.get());
        r = std::make_unique<Rig>();
        QVERIFY(r->start());
        app = r->app({"File", "Edit"});
        r->show({win("a", "org.example.Writer", QCoreApplication::applicationPid(), true)});
        QTRY_COMPARE(r->menu->titles(), QStringList({"File", "Edit"}));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "AppMenu", r->menu.get());
    }
    void init() { r->menu->setOpen(false); }
    void cleanup() { view.reset(); }
    void cleanupTestCase() {
        app.reset();
        r.reset();
    }

    void titlesFoldWhenTheyDoNotFit() {
        load("BarMenus.qml", {{"appName", "Writer"}, {"available", 900}, {"height", 40}});
        QTRY_VERIFY(item("menuTitle_1"));
        QVERIFY(item("appNameItem"));
        QVERIFY(!item("menuTitleMore"));
        view->rootObject()->setProperty("available", 110);
        QTRY_VERIFY(item("menuTitleMore"));
        QVERIFY(!item("menuTitle_1"));
        QVERIFY(view->rootObject()->property("fit").toInt() < 2);
    }
    void keysMoveBetweenMenusAndEscapeGivesTheFocusBack() {
        openPopup(0);
        QTRY_VERIFY(item("menuRow_m:101"));
        QTest::keyClick(view.get(), Qt::Key_Right);
        QTRY_VERIFY(item("menuRow_m:201"));
        QCOMPARE(current(), 1);
        QTest::keyClick(view.get(), Qt::Key_Left);
        QTRY_COMPARE(current(), 0);
        QSignalSpy closed(host.get(), &MenuHost::closeFinished);
        QTest::keyClick(view.get(), Qt::Key_Escape);
        QCOMPARE(closed.size(), 1);
        QTRY_VERIFY(r->verbs.contains(QStringList({"focus", "a"})));
        QCOMPARE(app->eventCount(), 0);
    }
    void movingAlongTheTitlesOpensTheNeighbour() {
        openPopup(0);
        QTRY_VERIFY(item("menuRow_m:101"));
        QTest::mouseMove(view.get(), QPoint(130, 20));
        QTest::mouseMove(view.get(), QPoint(190, 20));
        QTRY_COMPARE(current(), 1);
        QTRY_VERIFY(item("menuRow_m:201"));
    }
    void enterRunsExactlyOneAction() {
        openPopup(0);
        r->menu->setOpen(true);
        QTRY_VERIFY(item("menuRow_m:101") && item("menuRow_m:101")->hasActiveFocus());
        QTest::keyClick(view.get(), Qt::Key_Return);
        QTRY_COMPARE(app->eventCount(), 1);
        QTest::qWait(200);
        QCOMPARE(app->eventCount(), 1);
    }
    void theMenuUnderTheNameHidesAndQuits() {
        openPopup(-1);
        QTRY_VERIFY(item("menuRow_app.hide") && item("menuRow_app.quit"));
    }
};

QTEST_MAIN(TestBarMenus)
#include "test_barmenus.moc"
