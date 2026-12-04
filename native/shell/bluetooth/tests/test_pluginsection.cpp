// SPDX-License-Identifier: AGPL-3.0-or-later
// A plugin's audio.device section in the real sound menu: the plugin host starts the demo plugin's engine
// when its device shows, the bar draws every declarative widget in its own style, the widgets drive the
// engine's actions, and removing the plugin while the menu is open takes the section away cleanly.
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <QtTest>

#include "audio.h"
#include "bluezclient.h"
#include "fakeaudio.h"
#include "fakebluez.h"
#include "menuhost.h"
#include "pluginfaces.h"
#include "pluginfixture.h"
#include "pluginsupervisor.h"
#include "theme.h"

class TestPluginSection : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QTemporaryDir home;
    Theme theme;
    std::unique_ptr<FakeBluez> bz;
    std::unique_ptr<BluezClient> bt;
    std::unique_ptr<PluginRegistry> reg;
    std::unique_ptr<PluginSupervisor> sup;
    std::unique_ptr<PluginHostService> host;
    std::unique_ptr<PluginFaces> plugins;
    FakeAudioBackend audioBackend;
    std::unique_ptr<Audio> audio;
    std::unique_ptr<MenuHost> menu;
    std::unique_ptr<QQuickView> view;

    PluginRegistry::Paths paths() const {
        return {home.path() + "/plugins", home.path() + "/plugin-data", home.path() + "/plugins.json"};
    }
    static void walk(QQuickItem *i, QList<QQuickItem *> &all) { all << i; for (QQuickItem *c : i->childItems()) walk(c, all); }
    QList<QQuickItem *> all() { QList<QQuickItem *> a; walk(view->rootObject(), a); return a; }
    QQuickItem *visible(const QString &name) {
        for (QQuickItem *i : all()) if (i->objectName() == name && i->isVisible()) return i;
        return nullptr;
    }
    void click(QQuickItem *i) {
        QVERIFY(i);
        QTest::mouseClick(view.get(), Qt::LeftButton, {}, i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint());
    }
    QByteArray invokes() {
        QFile f(reg->dataDir("org.example.demo") + "/invokes.log");
        return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
    }

private slots:
    void initTestCase() {
        QVERIFY(bus.start());
        qputenv("DBUS_SESSION_BUS_ADDRESS", bus.address().toUtf8());  // the engine the host starts joins this bus
        auto bzc = bus.connect("bz");
        bz.reset(new FakeBluez(bzc));
        bz->addDevice("03", "Demo Buds", true, true, -40);
        bz->setKind("03", "audio-headset", {UUID_A2DP_SINK, Fixture::demoUuid()});
        bz->addDevice("02", "Studio Headphones", true, false, -50, 70);
        bz->setKind("02", "audio-headphones", {UUID_A2DP_SINK});
        QVERIFY(bzc.registerService(BZ));

        reg.reset(new PluginRegistry(paths()));
        QString err;
        QVERIFY2(reg->install(Fixture::writePackage(home.path() + "/pkg", Fixture::demoManifest()), &err), qPrintable(err));
        reg->watch();
        sup.reset(new PluginSupervisor(reg.get(), {}));
        host.reset(new PluginHostService(reg.get(), sup.get()));
        QVERIFY(host->start(bus.connect("host")));
        plugins.reset(new PluginFaces(paths(), bus.connect("faces")));

        bt.reset(new BluezClient(bus.connect("client")));
        bt->start();
        audioBackend.st.connected = true;
        audioBackend.st.defaultSink = "a";
        audioBackend.st.sinks << Fx::sink(1, "a", "Speakers");
        audio.reset(new Audio(&audioBackend));
        menu.reset(new MenuHost(nullptr, bt.get(), audio.get()));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", bt.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Audio", audio.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", menu.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Plugins", plugins.get());
        QTRY_COMPARE(bt->pairedAudioCount(), 2);

        view.reset(new QQuickView);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(900, 1800);
        view->setInitialProperties({{"barHeight", 40}, {"anchorRight", 880.0}});
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/AudioMenu.qml")));
        for (const auto &e : view->errors()) qWarning() << e.toString();
        QCOMPARE(view->status(), QQuickView::Ready);
        menu->setOpen(true, QStringLiteral("audio"));
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view.get()));
    }
    void cleanupTestCase() {
        view.reset();
        menu.reset();
        plugins.reset();
        host.reset();
        sup.reset();
        reg.reset();
        bt.reset();
        bz.reset();
    }

    // Only the device the matcher takes gets a way to open its details; opening them starts the engine.
    void matchingDeviceGetsTheSection() {
        QVERIFY(!sup->running("org.example.demo"));
        QQuickItem *expand = visible("btExpand");  // the headphones have no details (not the output, no plugin)
        QVERIFY(expand);
        int expanders = 0;
        for (QQuickItem *i : all()) if (i->objectName() == "btExpand" && i->isVisible()) ++expanders;
        QCOMPARE(expanders, 1);
        click(expand);
        QTRY_VERIFY(visible("pluginSection"));
        QTRY_VERIFY_WITH_TIMEOUT(sup->running("org.example.demo"), 15000);
        QTRY_VERIFY_WITH_TIMEOUT(visible("plugin_battery"), 15000);
    }
    void everyWidgetIsDrawn() {
        QTRY_VERIFY(visible("plugin_status"));
        QCOMPARE(visible("plugin_status")->property("text").toString(), QStringLiteral("<b>Demo</b> Model, ready"));
        // Plugin-supplied strings are text, never markup: every Text in the section is PlainText.
        QQuickItem *section = visible("pluginSection");
        QList<QQuickItem *> inside;
        walk(section, inside);
        int texts = 0;
        for (QQuickItem *i : inside)
            if (i->inherits("QQuickText")) { ++texts; QVERIFY2(i->property("textFormat").toInt() == 0, qPrintable(i->property("text").toString())); }
        QVERIFY(texts > 8);
        // No segment label is cut short at the menu's width.
        int segLabels = 0;
        for (QQuickItem *i : inside)
            if (i->objectName().startsWith(QStringLiteral("mode_")) && i->isVisible())
                for (QQuickItem *c : i->childItems())
                    if (c->inherits("QQuickText")) {
                        ++segLabels;
                        QVERIFY2(c->implicitWidth() <= c->width() + 0.5, qPrintable(c->property("text").toString()));
                    }
        QCOMPARE(segLabels, 4);
        QCOMPARE(visible("cell_left")->property("level").toInt(), 80);
        QCOMPARE(visible("cell_right")->property("charging").toBool(), true);
        QCOMPARE(visible("cell_case")->property("level").toInt(), -1);  // not 0
        QVERIFY(visible("mode_off") && visible("mode_on"));
        QVERIFY(visible("mode_off")->property("checked").toBool());
        QVERIFY(visible("toggle_on"));
        QVERIFY(visible("toggle_on")->property("checked").toBool());
        QVERIFY(visible("rename_name"));
        QVERIFY(visible("button_find"));
        QVERIFY(!visible("button_retry"));  // visibleIf "!ready"
        // The row's subtitle carries the plugin's summary.
        bool summary = false;
        for (QQuickItem *i : all())
            if (i->objectName() == "btDevice" && i->property("subtitle").toString().contains("L 80%  R 75%")) summary = true;
        QVERIFY(summary);
    }
    void widgetsDriveTheEngine() {
        click(visible("mode_on"));
        QTRY_VERIFY_WITH_TIMEOUT(invokes().contains("setMode on"), 15000);
        QTRY_VERIFY(visible("mode_on")->property("checked").toBool());
        click(visible("toggle_on"));
        QTRY_VERIFY_WITH_TIMEOUT(invokes().contains("setOn false"), 15000);
        QTRY_VERIFY(!visible("toggle_on")->property("checked").toBool());
        click(visible("button_find"));
        QTRY_VERIFY_WITH_TIMEOUT(invokes().contains("find"), 15000);
        click(visible("rename_name"));
        QQuickItem *field = visible("renameField_name");
        QTRY_VERIFY(field = visible("renameField_name"));
        for (const char c : QByteArray(" Two")) QTest::keyClick(view.get(), c);
        QTest::keyClick(view.get(), Qt::Key_Return);
        QTRY_VERIFY_WITH_TIMEOUT(invokes().contains("rename Demo Buds Two"), 15000);
    }
    // Removed while the menu shows it: the section goes, the engine stops, the bar does not fall over.
    void removeWhileOpen() {
        const qint64 pid = sup->pid("org.example.demo");
        QDBusMessage m = QDBusMessage::createMethodCall(PluginHostService::service(), PluginHostService::path(), PluginHostService::iface(), "Remove");
        m.setArguments({QStringLiteral("org.example.demo")});
        bus.connect("remover").asyncCall(m, 15000);
        QTRY_VERIFY(!visible("pluginSection"));
        QTRY_VERIFY(!sup->running("org.example.demo"));
        QVERIFY(pid > 0);
        QTest::qWait(300);
        QVERIFY(visible("btDevice"));  // the menu itself is fine
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
    }
};
QTEST_MAIN(TestPluginSection)
#include "test_pluginsection.moc"
