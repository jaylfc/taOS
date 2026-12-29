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
#include "menuexporter.h"
#include "menuhost.h"
#include "barprefs.h"
#include "tray/statusicons.h"
#include "nmclient.h"
#include "theme.h"
#include "thememanager.h"

static QString g_appBus;
class RigExporter : public MenuExporter {
    Q_OBJECT
public:
    explicit RigExporter(QObject *parent = nullptr) : MenuExporter(QDBusConnection::connectToBus(g_appBus, QStringLiteral("rig-window")), parent) {}
};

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
        // What taosqt gives a real app window, over the private bus.
        qmlRegisterType<RigExporter>("Taos", 1, 0, "MenuExport");
        qmlRegisterSingletonType("Taos", 1, 0, "Taos", [](QQmlEngine *, QJSEngine *js) {
            QJSValue o = js->newObject();
            o.setProperty(QStringLiteral("style"), QJSValue(QJSValue::NullValue));
            return o;
        });
        static ThemeManager::Options opts;
        opts.reduceMotion = true;
        static ThemeManager themes(&theme, opts);
        QString err;
        QVERIFY2(themes.start(&err), qPrintable(err));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", host.get());
        r = std::make_unique<Rig>();
        QVERIFY(r->start());
        g_appBus = r->bus.address();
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
    // Arrowing onto a row with a submenu keeps the keyboard on it; Right goes in, Left comes back.
    void theKeyboardGoesIntoASubmenu() {
        app->addItem(100, 102, {{"label", "Export"}, {"children-display", "submenu"}});
        app->addItem(102, 103, {{"label", "As PDF"}});
        app->emitLayoutUpdated(0);
        openPopup(0);
        r->menu->setOpen(true);
        QTRY_VERIFY(item("menuRow_m:102") && item("menuRow_m:101") && item("menuRow_m:101")->hasActiveFocus());
        QTest::keyClick(view.get(), Qt::Key_Down);
        QTest::qWait(100);
        QVERIFY(item("menuRow_m:102") && item("menuRow_m:102")->hasActiveFocus());
        QTest::keyClick(view.get(), Qt::Key_Right);
        QTRY_VERIFY(item("menuRow_m:103") && item("menuRow_m:103")->hasActiveFocus());
        QCOMPARE(current(), 0);
        QTest::keyClick(view.get(), Qt::Key_Left);
        QTRY_VERIFY(item("menuRow_m:102") && item("menuRow_m:102")->hasActiveFocus());
    }
    // The window's side: the shared app menu of every taOS app, over its own private bus.
    void aTaosWindowHidesItsMenuWhileTheBarShowsIt() {
        app.reset();  // the window of this process is the taOS window under test
        QDBusConnection::disconnectFromBus(r->connections.constFirst());
        QTRY_COMPARE(r->menu->titles(), QStringList());
        engine.addImportPath(QStringLiteral(TAOS_STYLE_DIR "/../.."));
        QQmlComponent c(&engine, QUrl::fromLocalFile(QStringLiteral(TAOS_STYLE_DIR "/TaosAppMenu.qml")));
        std::unique_ptr<QObject> menu(c.createWithInitialProperties({{"height", 24}}));
        QVERIFY2(menu, qPrintable(c.errorString()));
        auto *item = qobject_cast<QQuickItem *>(menu.get());
        QVERIFY(item);
        const QVariantList menus = menu->property("menus").toList();
        QStringList names;
        for (const QVariant &v : menus) names << v.toMap().value("text").toString();
        QCOMPARE(names, QStringList({"File", "Edit", "View", "Window", "Help"}));
        QQuickItem *button = nullptr;
        for (QQuickItem *child : item->childItems())
            if (child->objectName() == QLatin1String("windowMenuButton")) button = child;
        QVERIFY(button);
        QTRY_VERIFY(menu->property("shownInBar").toBool());
        QTRY_VERIFY(!button->property("visible").toBool() || !button->isVisible());
        QCOMPARE(item->implicitWidth(), 0.0);
        r->registrar->setActive(false);
        QTRY_VERIFY(!menu->property("shownInBar").toBool());
        QCOMPARE(item->implicitWidth(), 28.0);
        r->registrar->setActive(true);
        QTRY_VERIFY(menu->property("shownInBar").toBool());
    }
    void withoutABarTheWindowOpensTheSameMenusItself() {
        r->registrar->setActive(false);
        engine.addImportPath(QStringLiteral(TAOS_STYLE_DIR "/../.."));
        view = std::make_unique<QQuickView>(&engine, nullptr);
        view->resize(600, 400);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_STYLE_DIR "/TaosAppMenu.qml")));
        QCOMPARE(view->status(), QQuickView::Ready);
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view.get()));
        QQuickItem *menu = view->rootObject();
        QTRY_VERIFY(!menu->property("shownInBar").toBool());
        QVERIFY(QMetaObject::invokeMethod(menu, "focusMenu"));
        QObject *popup = menu->findChild<QObject *>(QStringLiteral("inWindowMenu"));
        QVERIFY(popup);
        QTRY_VERIFY(popup->property("opened").toBool());
        QCOMPARE(popup->property("count").toInt(), 5);  // File, Edit, View, Window, Help
        r->registrar->setActive(true);
        QTRY_VERIFY(menu->property("shownInBar").toBool());
    }
    // The bar's menu, and the window's own, take the keyboard: the Edit rows still belong to the text field.
    void editRowsKeepTheFieldWhileAMenuHasTheKeyboard() {
        engine.addImportPath(QStringLiteral(TAOS_STYLE_DIR "/../.."));
        QQuickView appWindow(&engine, nullptr);
        QQmlComponent c(&engine);
        c.setData("import QtQuick\nimport Taos.Style 1.0\nItem { property var host; width: 300; height: 200\n"
                  "TextInput { objectName: 'field'; width: 200; height: 20; text: 'hello'; focus: true }\n"
                  "TaosAppMenu { objectName: 'appMenu'; height: 24; y: 40; window: parent.host } }",
                  QUrl::fromLocalFile(QStringLiteral(TAOS_STYLE_DIR "/inline.qml")));
        std::unique_ptr<QObject> root(c.createWithInitialProperties({{"host", QVariant::fromValue<QObject *>(&appWindow)}}));
        QVERIFY2(root, qPrintable(c.errorString()));
        qobject_cast<QQuickItem *>(root.get())->setParentItem(appWindow.contentItem());
        appWindow.resize(300, 200);
        appWindow.show();
        appWindow.requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(&appWindow));
        auto *field = root->findChild<QQuickItem *>(QStringLiteral("field"));
        QObject *menu = root->findChild<QObject *>(QStringLiteral("appMenu"));
        field->forceActiveFocus();
        const auto selectAll = [menu] {
            for (const QVariant &m : menu->property("menus").toList())
                for (const QVariant &row : m.toMap().value("items").toList())
                    if (row.toMap().value("id") == QLatin1String("edit.all")) return row.toMap().value("enabled").toBool();
            return false;
        };
        QTRY_VERIFY(selectAll());
        QWindow overlay;
        overlay.show();
        overlay.requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(&overlay));
        QVERIFY(selectAll());
        QVERIFY(QMetaObject::invokeMethod(menu, "run", Q_ARG(QVariant, QStringLiteral("edit.all"))));
        QCOMPARE(field->property("selectedText").toString(), QStringLiteral("hello"));
        // And from the window's own menu, which takes the focus inside the window.
        overlay.hide();
        appWindow.requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(&appWindow));
        QQuickItem other(appWindow.contentItem());
        other.setFlag(QQuickItem::ItemIsFocusScope);
        other.setObjectName(QStringLiteral("somethingElse"));
        other.forceActiveFocus();
        QTRY_VERIFY(!selectAll());  // the person left the field
    }
    // A program with a status icon, over the same private bus.
    void aStatusIconIsNamedAndOpensItsMenu() {
        StatusIcons icons(r->bus.connect(QStringLiteral("bar-status")));
        icons.setLockProbe([] { return false; });
        icons.setActive(true);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "StatusIcons", &icons);
        QDBusConnection c = r->bus.connect(QStringLiteral("status-program"));
        r->connections << QStringLiteral("bar-status") << QStringLiteral("status-program");
        FakeDBusMenuServer program(c);
        program.objs["/StatusNotifierItem"]["org.kde.StatusNotifierItem"] =
            {{"Id", "sync"}, {"Title", "Sync"}, {"Status", "NeedsAttention"},
             {"Menu", QVariant::fromValue(QDBusObjectPath("/menu"))}};
        program.addItem(0, 1, {{"label", "Sync now"}});
        QDBusMessage m = QDBusMessage::createMethodCall("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                                                        "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem");
        m.setArguments({QStringLiteral("/StatusNotifierItem")});
        c.asyncCall(m);
        load("StatusArea.qml", {{"outputName", "x"}, {"height", 40}});
        QTRY_VERIFY(item("statusIcon_sync"));
        QVERIFY(item("attentionDot"));
        QTRY_COMPARE(QAccessible::queryAccessibleInterface(item("statusIcon_sync"))->text(QAccessible::Name),
                     QStringLiteral("Sync, needs attention"));
        QSignalSpy asked(host.get(), &MenuHost::openRequested);
        item("statusIcon_sync")->forceActiveFocus();
        QTest::keyClick(view.get(), Qt::Key_Menu);
        QCOMPARE(asked.size(), 1);
        QCOMPARE(host->menuKind(), QStringLiteral("status"));
        view.reset();
        load("AppMenuPopup.qml");
        QTRY_VERIFY(item("menuRow_m:1") && item("menuRow_m:1")->hasActiveFocus());
        QTest::keyClick(view.get(), Qt::Key_Return);
        QTRY_COMPARE(program.eventCount(), 1);
        view.reset();
        icons.setActive(false);
    }
    void theSettingsFileTurnsThingsOffAndKeepsTheOrder() {
        QTemporaryDir dir;
        const QString path = dir.filePath(QStringLiteral("taos/bar.json"));
        BarPrefs bar{path}, settings{path};
        QVERIFY(bar.globalMenu() && bar.statusIcons());
        QSignalSpy seen(&bar, &BarPrefs::changed);
        settings.setGlobalMenu(false);
        QTRY_VERIFY(!bar.globalMenu());
        settings.move({"a", "b", "c"}, "c", -1);
        QTRY_COMPARE(bar.statusOrder(), QStringList({"a", "c", "b"}));
        settings.move({"a", "c", "b"}, "a", -1);  // already first
        QCOMPARE(settings.statusOrder(), QStringList({"a", "c", "b"}));
    }
    // A program with a new id at every start must not fill the order for ever; names stand beside ids.
    void theOrderForgetsIconsThatAreGoneAndKnowsNames() {
        QTemporaryDir dir;
        BarPrefs prefs{dir.filePath(QStringLiteral("bar.json"))};
        prefs.remember({{"keeper", "Keeper"}});
        for (int i = 0; i < 70; ++i) {
            const QString id = QStringLiteral("app-%1").arg(1000 + i);
            prefs.remember({{"keeper", "Keeper"}, {id, "App"}});
        }
        QVERIFY(prefs.statusOrder().size() <= 64);
        QVERIFY(prefs.statusOrder().contains(QStringLiteral("app-1069")));
        QVERIFY(prefs.statusOrder().contains(QStringLiteral("keeper")));
        QCOMPARE(prefs.statusNames().value(QStringLiteral("keeper")).toString(), QStringLiteral("Keeper"));
        QVERIFY(prefs.statusNames().size() <= 64);
        QVERIFY(!prefs.foreignMenus());
    }
    void theMenuUnderTheNameHidesAndQuits() {
        openPopup(-1);
        QTRY_VERIFY(item("menuRow_app.hide") && item("menuRow_app.quit"));
    }
};

QTEST_MAIN(TestBarMenus)
#include "test_barmenus.moc"
