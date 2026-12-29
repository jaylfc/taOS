// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings: every pressable must have a 44 px touch reach in a phone window (../../tests/touchwalk.h).
// Fake engines and temporary folders, as in settings_shots and gpu_shots.
#include <QQmlApplicationEngine>
#include <QtQml/qqml.h>

#include "apphost.h"
#include "fakebluez.h"
#include "fakenm.h"
#include "rig.h"
#include "storeengine.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstSettingsTouch : public QObject
{
    Q_OBJECT
    PrivateBus m_bus;
    std::unique_ptr<FakeHost> m_fake;
    std::unique_ptr<FakeBluez> m_bluez;
    std::unique_ptr<Rig> m_rig;
    std::unique_ptr<Taos::Client> m_client;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;

    QQuickItem *item(const std::function<bool(QQuickItem *)> &which) { return findItem(m_win->contentItem(), which); }
    QQuickItem *withText(const char *property, const QString &text)
    {
        return item([&](QQuickItem *i) { return i->isVisible() && i->property(property).toString() == text; });
    }
    void show(const QString &section, const QString &setting = QString())
    {
        m_rig->ctx->nav()->setQuery(QString());
        m_rig->ctx->nav()->navigate(section, setting);
        m_win->setProperty("inDetail", true);
        QTest::qWait(700);
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY2(m_bus.start(), "no dbus-daemon");
        QDBusConnection bluez = m_bus.connect(QStringLiteral("fakebz"));
        m_bluez = std::make_unique<FakeBluez>(bluez);
        m_bluez->addDevice("05", "AirPods Pro", true, true, -40);
        m_bluez->addDevice("01", "Keyboard K380", true, true, -50, 90);
        bluez.registerService(BZ);
        m_fake = std::make_unique<FakeHost>();
        QVERIFY(m_fake->ok());
        m_rig = std::make_unique<Rig>(QStringLiteral("two.json"), true, m_bus.address());
        QTest::qWait(400);
        m_client = std::make_unique<Taos::Client>(hostOptions(m_fake->url()));
        m_client->setBearerToken(u"touch"_s);
        m_rig->ctx->gpu()->setClient(m_client.get());
        m_rig->ctx->gpu()->setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
        m_fake->config({{u"fixture"_s, u"two_mixed"_s}});

        m_session = std::make_unique<Taos::Session>(Taos::ClientOptions());
        Taos::registerQmlTypes();
        Taos::Store::registerStoreQmlTypes();
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.settings"_s);
        m_context->setStyle(m_rig->ctx->style());
        m_engine = std::make_unique<QQmlApplicationEngine>();
        m_context->setEngine(m_engine.get());
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", m_context.get());
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", m_rig->ctx);
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        m_engine->load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
        QVERIFY(!m_engine->rootObjects().isEmpty());
        m_win = qobject_cast<QQuickWindow *>(m_engine->rootObjects().first());
        QVERIFY(m_win);
        m_win->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        touch::toPhone(m_win);
        const QString error = touch::controls(m_engine.get());
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        m_engine.reset();
        m_context.reset();
        m_session.reset();
        m_rig.reset();
        m_client.reset();
        m_bluez.reset();
        m_fake.reset();
    }

    void section_list()
    {
        m_win->setProperty("inDetail", false);
        QTest::qWait(500);
        TOUCH_PAGE(m_win, "settings", u"section-list"_s);
    }
    // every section the catalogue has, so a new one is walked without a change here
    void sections()
    {
        QObject *catalog = m_rig->ctx->property("catalog").value<QObject *>();
        QVERIFY(catalog);
        const QVariantList sections = catalog->property("sections").toList();
        QVERIFY(!sections.isEmpty());
        QStringList failed;
        for (const QVariant &s : sections) {
            const QString id = s.toMap().value(u"id"_s).toString();
            show(id);
            if (id == u"gpu"_s) {
                m_rig->ctx->gpu()->refresh();
                QTest::qWait(1500);
            }
            const QString error = touch::check(m_win, u"settings"_s, id);
            if (!error.isEmpty())
                failed << id + u": "_s + error;
        }
        QVERIFY2(failed.isEmpty(), qPrintable(failed.join(u"; "_s)));
    }
    void gpu_engine()
    {
        show(u"gpu"_s);
        m_rig->ctx->gpu()->refresh();
        QTest::qWait(1500);
        m_rig->ctx->gpu()->select(u"engine"_s, u"image-maker"_s);
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "settings", u"gpu-engine"_s);
        m_rig->ctx->gpu()->closeSubject();
    }
    void picker_open()
    {
        show(u"lock"_s);
        QQuickItem *pick = item([](QQuickItem *i) { return i->isVisible() && i->isEnabled() && i->inherits("QQuickComboBox"); });
        QVERIFY(pick);
        auto *popup = pick->property("popup").value<QObject *>();
        QMetaObject::invokeMethod(popup, "open");
        QTest::qWait(500);
        // inside the window with a margin, every choice in view (there is room below), rows as wide as the list
        auto *list = popup->property("contentItem").value<QQuickItem *>();
        const QRectF box = touch::sceneRect(popup->property("background").value<QQuickItem *>());
        QVERIFY2(box.left() >= 5.5 && box.right() <= m_win->width() - 5.5,
                 qPrintable(u"the list spans x %1..%2 in a window %3 wide"_s.arg(box.left()).arg(box.right()).arg(m_win->width())));
        QVERIFY2(list->height() >= list->property("contentHeight").toReal() - 0.5,
                 qPrintable(u"the list shows %1 of %2"_s.arg(list->height()).arg(list->property("contentHeight").toReal())));
        QQuickItem *current = nullptr;
        QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, current), Q_ARG(int, pick->property("currentIndex").toInt()));
        QVERIFY(current);
        QCOMPARE(current->width(), list->width());
        TOUCH_PAGE(m_win, "settings", u"picker-open"_s);
        QMetaObject::invokeMethod(popup, "close");
    }
    // a list taller than its cap stays in the window and opens at the current choice
    void a_long_picker_list_fits_and_shows_the_choice_data()
    {
        QTest::addColumn<int>("y");
        QTest::addColumn<int>("x");
        QTest::newRow("near the top") << 100 << 100;
        QTest::newRow("near the bottom") << 1130 << 100;
        QTest::newRow("near the right edge") << 100 << 330;
        QTest::newRow("past the left edge") << 100 << -20;
    }
    void a_long_picker_list_fits_and_shows_the_choice()
    {
        QFETCH(int, y);
        QFETCH(int, x);
        QQmlComponent c(m_engine.get());
        c.setData(u"import QtQuick\nimport \".\"\nWindow { width: 540; height: 1200; visible: true\n"
                  "Picker { x: %2; y: %1; currentIndex: 25; model: Array.from({length: 30}, (v, i) => \"choice \" + i) } }"_s.arg(y).arg(x).toUtf8(),
                  QUrl(u"qrc:/my.taos.settings/probe.qml"_s));
        std::unique_ptr<QObject> o(c.create());
        auto *win = qobject_cast<QQuickWindow *>(o.get());
        QVERIFY2(win, qPrintable(c.errorString()));
        QVERIFY(QTest::qWaitForWindowExposed(win));
        QQuickItem *pick = findItem(win->contentItem(), [](QQuickItem *i) { return i->inherits("QQuickComboBox"); });
        QVERIFY(pick);
        auto *popup = pick->property("popup").value<QObject *>();
        QMetaObject::invokeMethod(popup, "open");
        QTest::qWait(400);
        auto *list = popup->property("contentItem").value<QQuickItem *>();
        QQuickItem *row = nullptr;
        QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, row), Q_ARG(int, 25));
        QVERIFY2(row, "the current choice has no row: the list did not scroll to it");
        const QRectF shown = touch::sceneRect(list), current = touch::sceneRect(row);
        QVERIFY2(QRectF(0, 0, 540, 1200).contains(shown), qPrintable(u"the list leaves the window: y %1 h %2"_s.arg(shown.y()).arg(shown.height())));
        QVERIFY2(shown.adjusted(-0.5, -0.5, 0.5, 0.5).contains(current), "the current choice is not in view");
        QVERIFY2(row->height() >= 44, qPrintable(u"a row is %1 high"_s.arg(row->height())));
        const QRectF box = touch::sceneRect(popup->property("background").value<QQuickItem *>());
        QVERIFY2(box.left() >= 5.5 && box.right() <= 534.5, qPrintable(u"the list spans x %1..%2"_s.arg(box.left()).arg(box.right())));
        QVERIFY2(box.height() >= 1100, qPrintable(u"the list takes %1 of the window's 1200"_s.arg(box.height())));
        QCOMPARE(row->width(), list->width());
    }
    void gpu_limit_field()
    {
        show(u"gpu"_s);
        m_rig->ctx->gpu()->refresh();
        QTest::qWait(1500);
        m_rig->ctx->gpu()->select(u"model"_s, u"notes-writer"_s);   // a model: its memory can be limited
        QTest::qWait(600);
        QQuickItem *editor = item([](QQuickItem *i) { return i->property("advancedOpen").isValid() && i->property("limitOn").isValid(); });
        QVERIFY(editor);
        editor->setProperty("advancedOpen", true);
        editor->setProperty("limitOn", true);
        QTest::qWait(500);
        QQuickItem *limit = withText("label", u"Memory limit in GB"_s);
        QVERIFY2(limit && limit->isEnabled(), "no memory limit field to measure");
        TOUCH_PAGE(m_win, "settings", u"gpu-limit"_s);
        m_rig->ctx->gpu()->closeSubject();
    }
    // the rename row comes from a plugin's declaration (the earbuds'); a stand-in for its face is enough to draw it
    void plugin_rename()
    {
        QQmlComponent c(m_engine.get());
        c.setData("import QtQuick\nimport \".\"\nWindow { width: 540; height: 1200; visible: true\n"
                  "  QtObject { id: fake; property int revision: 1; property string settingsTitle: \"Earbuds\"; property bool available: true\n"
                  "    property string settingsVisibleIf: \"\"; property string errorText: \"\"\n"
                  "    property var settingsSection: [{type: \"rename\", label: \"Name\", bind: \"name\", action: \"rename\"},\n"
                  "                                   {type: \"button\", label: \"Forget\", action: \"forget\"}]\n"
                  "    function test(x) { return true } function str(x) { return \"Buds\" } function ensure() {} function invoke(a, b) {} }\n"
                  "  PluginPanel { x: 16; y: 100; width: 508; face: fake; active: true } }\n",
                  QUrl(u"qrc:/my.taos.settings/probe.qml"_s));
        std::unique_ptr<QObject> o(c.create());
        auto *win = qobject_cast<QQuickWindow *>(o.get());
        QVERIFY2(win, qPrintable(c.errorString()));
        QVERIFY(QTest::qWaitForWindowExposed(win));
        QTest::qWait(400);
        // a new name typed, so Rename can be pressed and is measured
        QQuickItem *name = findItem(win->contentItem(), [](QQuickItem *i) { return i->inherits("QQuickTextField"); });
        QVERIFY(name);
        name->setProperty("text", u"Desk buds"_s);
        QTest::qWait(200);
        TOUCH_PAGE(win, "settings", u"plugin-rename"_s);
    }
    // a web app's row in Settings > Apps, opened and then renaming; a stand-in for the overview is enough to draw it
    void web_app_row_data()
    {
        QTest::addColumn<bool>("renaming");
        QTest::newRow("web-app-open") << false;
        QTest::newRow("web-app-rename") << true;
    }
    void web_app_row()
    {
        QFETCH(bool, renaming);
        QQmlComponent c(m_engine.get());
        c.setData(u"import QtQuick\nimport \".\"\nWindow { width: 540; height: 1200; visible: true\n"
                  "  QtObject { id: fake; property int revision: 1; function webapps() { return { isBusy: function(id) { return false }, busyText: function(id) { return \"\" } } } }\n"
                  "  SettingGroup { x: 16; y: 100; width: 508; heading: \"Web apps\"\n"
                  "    WebAppRow { overview: fake; open: true; renaming: %1\n"
                  "                inst: ({id: \"a\", name: \"Video\", host: \"example.org\", sizeText: \"2 MB\", lastUsedText: \"today\", app_id: \"web.a\", letter: \"V\"}) }\n"
                  "    WebAppRow { overview: fake; inst: ({id: \"b\", name: \"Mail\", host: \"example.net\", sizeText: \"1 MB\", lastUsedText: \"today\", letter: \"M\"}) }\n"
                  "  } }\n"_s.arg(renaming ? u"true"_s : u"false"_s).toUtf8(),
                  QUrl(u"qrc:/my.taos.settings/probe.qml"_s));
        std::unique_ptr<QObject> o(c.create());
        auto *win = qobject_cast<QQuickWindow *>(o.get());
        QVERIFY2(win, qPrintable(c.errorString()));
        QVERIFY(QTest::qWaitForWindowExposed(win));
        QTest::qWait(400);
        TOUCH_PAGE(win, "settings", QString::fromLatin1(QTest::currentDataTag()));
    }
    // Switch is off until an address is typed
    void controller_typed()
    {
        show(u"controller"_s);
        QQuickItem *address = item([](QQuickItem *i) {
            return i->isVisible() && i->property("placeholderText").toString().startsWith(u"http://controller"_s);
        });
        QVERIFY(address);
        address->setProperty("text", u"http://127.0.0.1:1"_s);
        const auto reset = qScopeGuard([address] { address->setProperty("text", QString()); });
        QTRY_VERIFY(item([](QQuickItem *i) { return i->isVisible() && i->isEnabled() && i->property("text").toString() == u"Switch"_s
                                                    && i->property("pressed").isValid(); }));
        TOUCH_PAGE(m_win, "settings", u"controller-typed"_s);
    }
    void wifi_password()
    {
        QDBusConnection bus = m_bus.connect(QStringLiteral("fakenm"));
        FakeNm nm(bus);
        nm.addWifi(30);
        nm.addAp(u"Neighbour"_s, 55, true);
        QVERIFY(bus.registerService(NM));
        const auto done = qScopeGuard([&] { bus.unregisterService(NM); });
        show(u"network"_s);
        QObject *wifi = m_rig->ctx->property("wifi").value<QObject *>();
        QVERIFY(wifi);
        QTRY_VERIFY(withText("ssid", u"Neighbour"_s));
        QMetaObject::invokeMethod(wifi, "connectTo", Q_ARG(QString, u"Neighbour"_s));
        const auto field = [this] { return item([](QQuickItem *i) { return i->isVisible() && i->property("echoMode").toInt() == 2 && i->property("placeholderText").isValid(); }); };
        QTRY_VERIFY(field());
        QTest::qWait(400);
        TOUCH_PAGE(m_win, "settings", u"network-password"_s);
        QMetaObject::invokeMethod(wifi, "cancelPassword");
    }
    void bluetooth_code()
    {
        show(u"network"_s);
        QTRY_VERIFY(!m_bluez->agentPath.isEmpty());
        QDBusMessage ask = QDBusMessage::createMethodCall(m_bluez->agentSender, m_bluez->agentPath, u"org.bluez.Agent1"_s, u"RequestPinCode"_s);
        ask.setArguments({QVariant::fromValue(QDBusObjectPath(HCI + u"/dev_05"_s))});
        m_bluez->bus().asyncCall(ask, 30000);
        QTest::qWait(600);
        QQuickItem *field = item([](QQuickItem *i) { return i->isVisible() && i->inherits("QQuickTextField") && i->width() == 140; });
        QVERIFY2(field, "the code row did not open");
        TOUCH_PAGE(m_win, "settings", u"network-bt-code"_s);
        QMetaObject::invokeMethod(m_rig->ctx->property("bluetooth").value<QObject *>(), "respond", Q_ARG(bool, false), Q_ARG(QString, QString()));
    }
    void lock_advanced()
    {
        show(u"lock"_s, u"lock.keepOnMedia"_s);
        TOUCH_PAGE(m_win, "settings", u"lock-advanced"_s);
    }
    void search()
    {
        show(u"appearance"_s);
        m_win->setProperty("inDetail", false);
        m_rig->ctx->nav()->setQuery(u"zoom"_s);
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "settings", u"search"_s);
        m_rig->ctx->nav()->setQuery(QString());
    }
    void display_keep_bar()
    {
        show(u"display"_s);
        DisplayController *c = m_rig->ctx->display()->controller();
        const QVariantMap o = c->outputs().first().toMap();
        for (const QVariant &v : o.value(u"rates"_s).toList())
            if (!v.toMap().value(u"current"_s).toBool()) {
                c->setRefresh(o.value(u"name"_s).toString(), v.toMap().value(u"mHz"_s).toInt());
                break;
            }
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "settings", u"display-keep"_s);
        c->revert();
    }
};

TOUCH_MAIN(TstSettingsTouch)
#include "tst_settings_touch.moc"
