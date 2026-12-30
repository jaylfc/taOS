// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusConnection>
#include <QDir>
#include <QFile>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QtTest>

#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "brightness.h"
#include "displayconfig.h"
#include "displaycontroller.h"
#include "dockcontroller.h"
#include "fakenm.h"
#include "fakescreensaver.h"
#include "glasspanels.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "pluginfaces.h"
#include "pluginregistry.h"
#include "brightness.h"
#include "quickhost.h"
#include "quicktools.h"
#include "toastsettings.h"
#include "swayrunner.h"
#include "theme.h"
#include "thememanager.h"
#include "toastsettings.h"

namespace {
class FakeAudioBackend final : public AudioBackend {
public:
    explicit FakeAudioBackend(QObject *parent = nullptr) : AudioBackend(parent) {
        m_state.connected = true;
        AudioDevice sink;
        sink.isSink = true;
        sink.index = 1;
        sink.name = QStringLiteral("speakers");
        sink.description = QStringLiteral("Built-in Speakers");
        sink.volume = 68;
        sink.mute = false;
        m_state.sinks << sink;
        m_state.defaultSink = sink.name;

        AudioDevice src;
        src.isSink = false;
        src.index = 2;
        src.name = QStringLiteral("mic");
        src.description = QStringLiteral("Built-in Mic");
        src.volume = 80;
        src.mute = false;
        m_state.sources << src;
        m_state.defaultSource = src.name;
    }
    const AudioState &state() const override { return m_state; }
    void setDefault(bool, const QString &) override {}
    void setVolume(bool, quint32, int) override {}
    void setMute(bool, quint32, bool) override {}
    void setPort(bool, quint32, const QString &) override {}
    void setCardProfile(quint32, const QString &) override {}
    void startMeter(const QString &) override { ++startMeterCalls; }
    void stopMeter() override { ++stopMeterCalls; }
    int startMeterCalls = 0;
    int stopMeterCalls = 0;
private:
    AudioState m_state;
};

class FakeSwayRunner final : public SwayRunner {
public:
    bool withOutput = false;
    int currentRefresh = 60000;
    Result run(const QStringList &args) override {
        Result r;
        if (!withOutput) {
            r.ok = false;
            r.error = QStringLiteral("not running under sway");
            return r;
        }
        r.ok = true;
        if (args.contains(QStringLiteral("get_outputs"))) {
            r.out = QByteArray(
                "[{\"name\":\"DP-1\",\"active\":true,\"make\":\"Demo\",\"model\":\"Screen\",\"scale\":1.0,"
                "\"current_mode\":{\"width\":2560,\"height\":1440,\"refresh\":" + QByteArray::number(currentRefresh) + "},"
                "\"modes\":[{\"width\":2560,\"height\":1440,\"refresh\":60000},"
                "{\"width\":2560,\"height\":1440,\"refresh\":120000}]}]");
        } else if (args.contains(QStringLiteral("get_tree"))) {
            r.out = QByteArray("{\"nodes\":[]}");
        } else {
            for (const QString &a : args) {
                if (a.contains(QStringLiteral("120"))) currentRefresh = 120000;
                else if (a.contains(QStringLiteral("60"))) currentRefresh = 60000;
            }
            r.out = QByteArray("[{\"success\":true}]");
        }
        return r;
    }
};

static void collectItems(QQuickItem *item, const std::function<bool(QQuickItem *)> &pred, QList<QQuickItem *> &out) {
    if (!item) return;
    if (pred(item)) out << item;
    for (QQuickItem *c : item->childItems()) collectItems(c, pred, out);
}

static QString makeFakeBatterySys(const QString &base, int pct, bool charging) {
    const QString bat = base + QStringLiteral("/sys/class/power_supply/BAT0");
    QDir().mkpath(bat);
    auto write = [&](const QString &name, const QByteArray &val) {
        QFile f(bat + QLatin1Char('/') + name);
        if (f.open(QIODevice::WriteOnly)) f.write(val);
    };
    write(QStringLiteral("type"), "Battery\n");
    write(QStringLiteral("capacity"), QByteArray::number(pct) + "\n");
    write(QStringLiteral("status"), charging ? "Charging\n" : "Discharging\n");
    return base;
}
}   // namespace

class DockStatusQmlTest : public QObject {
    Q_OBJECT
private slots:
    void statusFaceAndQuickSettingsReviewPoints() {
        QTemporaryDir tmp;
        Theme theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());
        DockController::Options opt;
        opt.engine = QStringLiteral("fake");
        opt.configPath = tmp.path() + QStringLiteral("/dock.json");   // never the person's own file
        DockController dock(opt);
        QStringList launched;
        dock.setLauncherForTests([&](const QString &prog, const QStringList &args) {
            launched << (prog + QLatin1Char(' ') + args.join(QLatin1Char(' ')));
        });
        const QString netRoot = tmp.path() + QStringLiteral("/netsys");
        const QString sysNet = netRoot + QStringLiteral("/sys/class/net");
        QVERIFY(QDir().mkpath(sysNet));
        Network network(netRoot);
        PrivateBus pbus;
        QVERIFY2(pbus.start(), "dbus-daemon");
        QDBusConnection fakeSrvBus = pbus.connect(QStringLiteral("dockstatus-nm-srv"));
        QDBusConnection fakeCliBus = pbus.connect(QStringLiteral("dockstatus-nm-cli"));
        QVERIFY(fakeSrvBus.isConnected() && fakeCliBus.isConnected());
        FakeNm fakeNm(fakeSrvBus);
        fakeNm.addWifi(30);
        fakeNm.addAp(QStringLiteral("Office-5G"), 85, true);
        fakeNm.addAp(QStringLiteral("Guest"), 50, false);
        fakeNm.addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        fakeNm.addEthernet(20, false, 0, QStringLiteral("eno2"));
        QVERIFY(fakeSrvBus.registerService(NM));
        NmClient nm(fakeCliBus);
        nm.setAddressReader([](const QString &) { return QStringLiteral("192.0.2.20"); });
        network.attachNm(&nm);
        nm.start();
        QTRY_COMPARE_WITH_TIMEOUT(nm.networks()->rowCount(), 2, 3000);
        BluezClient bluez(QDBusConnection::systemBus());
        FakeAudioBackend backend;
        Audio audio(&backend);
        MenuHost menuHost(&nm, &bluez, &audio);
        const QString batRoot = makeFakeBatterySys(tmp.path() + QStringLiteral("/batsys"), 82, false);
        Battery battery(batRoot);
        QVERIFY(battery.present());
        FakeSwayRunner swayMsg;
        DisplayController display(&swayMsg, DisplayConfigFile(tmp.path() + QStringLiteral("/display.json")));
        display.setSettleMs(0);
        PluginFaces plugins(PluginRegistry::Paths::defaults(), QDBusConnection::sessionBus());
        // Brightness with no screen to talk to, a session on the private bus and Do Not Disturb in a temporary file.
        Brightness brightness([](const QString &, const QStringList &, const Brightness::Done &done) { done(false, {}); },
                              tmp.path() + QStringLiteral("/nobacklight"));
        FakeScreenSaver saver;
        QDBusConnection lockBus = pbus.connect(QStringLiteral("dockstatus-lock"));
        QVERIFY(lockBus.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), &saver,
                                       QDBusConnection::ExportAllSlots | QDBusConnection::ExportAllSignals));
        QVERIFY(lockBus.registerService(QStringLiteral("org.freedesktop.ScreenSaver")));
        QuickTools session(fakeCliBus, {}, [](const QString &) { return true; });
        ToastSettings notify(tmp.path() + QStringLiteral("/notifications.json"));
        QTRY_VERIFY(!session.locked());
        QuickHost host;
        host.setCloseMenu([&dock] { dock.closeMenu(); });
        host.setRunCommand([&dock](const QString &p, const QStringList &a) { dock.runCommand(p, a); });

        for (const char *uri : {"Taos.Dock", "Taos.QuickSettings"}) {
            qmlRegisterSingletonInstance(uri, 1, 0, "Theme", &theme);
            qmlRegisterSingletonInstance(uri, 1, 0, "Themes", &themes);
            qmlRegisterSingletonInstance(uri, 1, 0, "Network", &network);
            qmlRegisterSingletonInstance(uri, 1, 0, "Wifi", &nm);
            qmlRegisterSingletonInstance(uri, 1, 0, "Bluetooth", &bluez);
            qmlRegisterSingletonInstance(uri, 1, 0, "Audio", &audio);
            qmlRegisterSingletonInstance(uri, 1, 0, "Battery", &battery);
            qmlRegisterSingletonInstance(uri, 1, 0, "Brightness", &brightness);
            qmlRegisterSingletonInstance(uri, 1, 0, "Session", &session);
            qmlRegisterSingletonInstance(uri, 1, 0, "Notify", &notify);
            qmlRegisterSingletonInstance(uri, 1, 0, "Host", &host);
        }
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());

        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Themes", &themes);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Network", &network);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Wifi", &nm);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", &bluez);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Audio", &audio);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Battery", &battery);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Display", &display);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", &menuHost);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Plugins", &plugins);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Brightness", &brightness);

        QQmlEngine engine;
        const QString shotsDir = qEnvironmentVariable("TAOS_G2_SHOTS_DIR");
        if (!shotsDir.isEmpty()) QDir().mkpath(shotsDir);

        // Point 1, 2, 3, 5, 7, 8 on QuickSettings.qml
        {
            QQuickView v(&engine, nullptr);
            v.setResizeMode(QQuickView::SizeRootObjectToView);
            v.setInitialProperties({{QStringLiteral("anchorX"), 640}, {QStringLiteral("anchorY"), 700},
                                    {QStringLiteral("edge"), QStringLiteral("bottom")}});
            v.resize(1280, 720);
            v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_QUICKSETTINGS_QML_DIR "/QuickSettings.qml")));
            QVERIFY2(v.errors().isEmpty(), qPrintable(v.errors().isEmpty() ? QString() : v.errors().first().toString()));
            QQuickItem *root = v.rootObject();
            // Two cable ports share one tile that says how many; their own switches are on the network page.
            const std::function<QQuickItem *(QQuickItem *, const QString &)> named = [&named](QQuickItem *i, const QString &n) -> QQuickItem * {
                if (i->objectName() == n) return i;
                for (QQuickItem *c : i->childItems())
                    if (QQuickItem *hit = named(c, n)) return hit;
                return nullptr;
            };
            QTRY_VERIFY(named(root, QStringLiteral("tile-ethernet-subtitle")));
            QTRY_COMPARE(named(root, QStringLiteral("tile-ethernet-subtitle"))->property("text").toString(),
                         QStringLiteral("1 of 2 ports"));
            QVERIFY(root != nullptr);
            v.show();
            QTest::qWait(60);

            // Point 1: Opening QuickSettings on main page must NOT start the mic meter.
            QCOMPARE(backend.startMeterCalls, 0);

            // Point 5: Switched-on tile (Sound is active because Audio hasOutput && !muted) icon colour must be Theme.accentText.
            QList<QQuickItem *> soundIcons;
            collectItems(root, [](QQuickItem *i) { return i->property("name").toString() == QStringLiteral("snd") && i->property("color").isValid(); }, soundIcons);
            QVERIFY(!soundIcons.isEmpty());
            QCOMPARE(soundIcons.first()->property("color").value<QColor>(), theme.accentText());

            // Point 7: With Display.outputs empty (KWin), clicking Display opens taos-settings --section display instead of empty subpage.
            QCOMPARE(display.outputs().size(), 0);
            QList<QQuickItem *> dispBtns;
            collectItems(root, [](QQuickItem *i) { return i->objectName() == QStringLiteral("action-display"); }, dispBtns);
            QCOMPARE(dispBtns.size(), 1);
            QMetaObject::invokeMethod(dispBtns.first(), "clicked");
            QTest::qWait(40);
            QCOMPARE(root->property("subpage").toString(), QString());
            QVERIFY2(launched.contains(QStringLiteral("taos-settings --section display")), qPrintable(launched.join(QStringLiteral(", "))));

            // Point 1 (entering audio starts meter) + subLoader holds AudioMenuBody.
            root->setProperty("subpage", QStringLiteral("audio"));
            QTest::qWait(60);
            QVERIFY(backend.startMeterCalls >= 1);
            QQuickItem *loader = root->findChild<QQuickItem *>(QStringLiteral("subLoader"));
            QVERIFY(loader != nullptr);
            QQuickItem *loadedAudio = qobject_cast<QQuickItem *>(loader->property("item").value<QObject *>());
            QVERIFY(loadedAudio != nullptr);
            QVERIFY(loadedAudio->objectName() == QStringLiteral("audioMenuBody"));

            // Point 2: MenuHost openRequested("network") while on another page switches to "net" (with BtRequestCard).
            menuHost.openNetwork(QStringLiteral("DP-1"), 1200);
            QTest::qWait(60);
            QCOMPARE(root->property("subpage").toString(), QStringLiteral("net"));
            QQuickItem *loadedNet = qobject_cast<QQuickItem *>(loader->property("item").value<QObject *>());
            QVERIFY(loadedNet != nullptr);
            QVERIFY(loadedNet->objectName() == QStringLiteral("netMenuBody"));
            for (const QString &iface : {QStringLiteral("enp6s0"), QStringLiteral("eno2")}) {
                QQuickItem *sw = named(loadedNet, QStringLiteral("portSwitch-") + iface);
                QVERIFY2(sw && sw->isEnabled(), qPrintable(iface));
            }

            // Point 8: Wi-Fi rows in NetMenuBody inside QuickSettings must have full body width (not 0).
            QList<QQuickItem *> wifiRows;
            collectItems(loadedNet, [](QQuickItem *i) {
                const QString t = i->property("title").toString();
                return t == QStringLiteral("Office-5G") || t == QStringLiteral("Guest");
            }, wifiRows);
            QCOMPARE(wifiRows.size(), 2);
            for (QQuickItem *r : wifiRows) {
                QVERIFY2(r->width() >= loadedNet->width() - 2 && r->width() > 200,
                         qPrintable(QStringLiteral("row width=%1 body width=%2").arg(r->width()).arg(loadedNet->width())));
            }

            // Point 3: Display trial active -> Escape, Back, and outside click revert instead of losing the question.
            swayMsg.withOutput = true;
            QVERIFY(display.refresh());
            QVERIFY(display.outputs().size() == 1);
            QVERIFY(display.setRefresh(QStringLiteral("DP-1"), 120000));
            QVERIFY(display.trialActive());
            QTest::qWait(60);
            QCOMPARE(root->property("subpage").toString(), QStringLiteral("display"));
            QQuickItem *loadedDisp = qobject_cast<QQuickItem *>(loader->property("item").value<QObject *>());
            QVERIFY(loadedDisp != nullptr);
            QVERIFY(loadedDisp->objectName() == QStringLiteral("displayMenuBody"));
            QTest::keyClick(&v, Qt::Key_Escape);
            QTest::qWait(40);
            QVERIFY(!display.trialActive());
            QCOMPARE(swayMsg.currentRefresh, 60000);
        }

        // Point 4: StatusFace content fits inside its slot for small, default, large, bottom and side, with BT + battery.
        // Side dock keeps a fixed compact height regardless of Bluetooth / battery indicators.
        dock.settings()->set(QStringLiteral("position"), QStringLiteral("left"));
        dock.settings()->set(QStringLiteral("size"), QStringLiteral("medium"));
        dock.setStatusIndicators(false, false);
        const int sideRow = dock.model()->rowForKey(QStringLiteral("system:status"));
        QVERIFY(sideRow >= 0);
        const int sideLenBase = dock.itemSlots().at(sideRow).toMap().value(QStringLiteral("length")).toInt();
        dock.setStatusIndicators(true, true);
        const int sideLenFull = dock.itemSlots().at(sideRow).toMap().value(QStringLiteral("length")).toInt();
        QCOMPARE(sideLenFull, sideLenBase);
        QVERIFY(sideLenFull <= dock.layout().cell);

        dock.setStatusIndicators(true, battery.present());
        for (const QString &pos : {QStringLiteral("bottom"), QStringLiteral("left")}) {
            for (const QString &sz : {QStringLiteral("small"), QStringLiteral("medium"), QStringLiteral("large")}) {
                dock.settings()->set(QStringLiteral("position"), pos);
                dock.settings()->set(QStringLiteral("size"), sz);
                const int row = dock.model()->rowForKey(QStringLiteral("system:status"));
                QVERIFY(row >= 0);
                const QVariantMap slotGeom = dock.itemSlots().at(row).toMap();
                const int slotW = dock.vertical() ? dock.layout().strip.width() : slotGeom.value(QStringLiteral("length")).toInt();
                const int slotH = dock.vertical() ? slotGeom.value(QStringLiteral("length")).toInt() : dock.layout().strip.height();

                QQuickView v(&engine, nullptr);
                v.setResizeMode(QQuickView::SizeRootObjectToView);
                v.setInitialProperties({{QStringLiteral("vertical"), dock.vertical()}});
                v.resize(slotW, slotH);
                v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/StatusFace.qml")));
                QVERIFY2(v.errors().isEmpty(), qPrintable(v.errors().isEmpty() ? QString() : v.errors().first().toString()));
                v.show();
                QTest::qWait(40);
                QQuickItem *content = v.rootObject()->findChild<QQuickItem *>(QStringLiteral("statusContent"));
                QVERIFY(content != nullptr);
                const qreal renderedW = content->implicitWidth() * content->scale();
                const qreal renderedH = content->implicitHeight() * content->scale();
                QVERIFY2(renderedW <= v.width() && renderedH <= v.height(),
                         qPrintable(QStringLiteral("pos=%1 sz=%2 content=%3x%4 slot=%5x%6")
                                        .arg(pos, sz).arg(renderedW).arg(renderedH)
                                        .arg(v.width()).arg(v.height())));
                if (!shotsDir.isEmpty() && sz == QStringLiteral("medium")) {
                    v.grabWindow().save(shotsDir + QStringLiteral("/status-island-%1-dark.png").arg(pos));
                }
            }
        }

        // Cells theme: status item inside Dock.qml must still show a visible statusContent (never empty).
        {
            const ThemeDef *baseDef = themes.catalog().find(QStringLiteral("graphite"));
            QVERIFY(baseDef != nullptr);
            ThemeDef cellsDef = *baseDef;
            cellsDef.layout.dock = QStringLiteral("cells");
            QVERIFY(theme.apply(cellsDef, QStringLiteral("dark"), true));
            QCOMPARE(theme.dockMode(), QStringLiteral("cells"));
            dock.setThemeStyle(theme.dockZones(), true);
            dock.settings()->set(QStringLiteral("position"), QStringLiteral("bottom"));
            dock.settings()->set(QStringLiteral("size"), QStringLiteral("medium"));
            QQuickView dv(&engine, nullptr);
            dv.setResizeMode(QQuickView::SizeRootObjectToView);
            dv.resize(dock.layout().surface);
            dv.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
            QVERIFY2(dv.errors().isEmpty(), qPrintable(dv.errors().isEmpty() ? QString() : dv.errors().first().toString()));
            dv.show();
            QTest::qWait(60);
            QList<QQuickItem *> found;
            collectItems(dv.rootObject(), [](QQuickItem *i) { return i->objectName() == QStringLiteral("dock-item:system:status"); }, found);
            QCOMPARE(found.size(), 1);
            QList<QQuickItem *> sc;
            collectItems(found.first(), [](QQuickItem *i) { return i->objectName() == QStringLiteral("statusContent"); }, sc);
            QCOMPARE(sc.size(), 1);
            QVERIFY(sc.first()->isVisible());
            if (!shotsDir.isEmpty()) dv.grabWindow().save(shotsDir + QStringLiteral("/dock-cells-status.png"));
            QVERIFY(theme.apply(*baseDef, QStringLiteral("dark"), true));
            dock.setThemeStyle(theme.dockZones(), false);

            // Side dock full strip screenshot
            if (!shotsDir.isEmpty()) {
                dock.settings()->set(QStringLiteral("position"), QStringLiteral("left"));
                QQuickView sv(&engine, nullptr);
                sv.setResizeMode(QQuickView::SizeRootObjectToView);
                sv.resize(dock.layout().surface);
                sv.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
                sv.show();
                QTest::qWait(60);
                sv.grabWindow().save(shotsDir + QStringLiteral("/dock-side-status.png"));
            }
        }

        // 16871 (1)(2)(4): Network.kind "wired" draws ethPath, "wifi" draws wifi arcs with strength,
        // Capture requested screenshots when TAOS_G2_SHOTS_DIR is set (dark + light, all 3 subpages, side dock).
        if (!shotsDir.isEmpty()) {
            swayMsg.withOutput = true;
            display.refresh();
            for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
                themes.setMode(mode);
                QTest::qWait(40);
                QQuickView v(&engine, nullptr);
                v.setResizeMode(QQuickView::SizeRootObjectToView);
                v.setInitialProperties({{QStringLiteral("anchorX"), 640}, {QStringLiteral("anchorY"), 700},
                                        {QStringLiteral("edge"), QStringLiteral("bottom")}});
                v.resize(1280, 720);
                v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_QUICKSETTINGS_QML_DIR "/QuickSettings.qml")));
                v.show();
                QTest::qWait(80);
                v.grabWindow().save(shotsDir + QStringLiteral("/quicksettings-main-%1.png").arg(mode));
                for (const QString &sp : {QStringLiteral("net"), QStringLiteral("audio"), QStringLiteral("display")}) {
                    v.rootObject()->setProperty("subpage", sp);
                    QTest::qWait(80);
                    v.grabWindow().save(shotsDir + QStringLiteral("/quicksettings-%1-%2.png").arg(sp, mode));
                }
            }
            themes.setMode(QStringLiteral("light"));
            QTest::qWait(40);
            dock.settings()->set(QStringLiteral("position"), QStringLiteral("bottom"));
            dock.settings()->set(QStringLiteral("size"), QStringLiteral("medium"));
            const int row = dock.model()->rowForKey(QStringLiteral("system:status"));
            const int sw = dock.itemSlots().at(row).toMap().value(QStringLiteral("length")).toInt();
            const int sh = dock.layout().strip.height();
            QQuickView vl(&engine, nullptr);
            vl.setResizeMode(QQuickView::SizeRootObjectToView);
            vl.setInitialProperties({{QStringLiteral("vertical"), false}});
            vl.resize(sw - 12, sh - 12);
            vl.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/StatusFace.qml")));
            vl.show();
            QTest::qWait(60);
            vl.grabWindow().save(shotsDir + QStringLiteral("/status-island-bottom-light.png"));
        }

        // Verify StatusFace switches on the real Network::kind() values ("wired", "wifi", "offline")
        // and that default status labelPx is 14 px.
        {
            fakeSrvBus.unregisterService(NM);
            QTRY_VERIFY_WITH_TIMEOUT(!nm.available(), 3000);
            QQuickView nv(&engine, nullptr);
            nv.setResizeMode(QQuickView::SizeRootObjectToView);
            nv.setInitialProperties({{QStringLiteral("vertical"), false}});
            nv.resize(200, 40);
            nv.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/StatusFace.qml")));
            QVERIFY2(nv.errors().isEmpty(), qPrintable(nv.errors().isEmpty() ? QString() : nv.errors().first().toString()));
            nv.show();
            QTest::qWait(40);
            QCOMPARE(nv.rootObject()->property("labelPx").toInt(), 14);
            QQuickItem *hRow = nv.rootObject()->findChild<QQuickItem *>(QStringLiteral("statusContent"));
            QVERIFY(hRow != nullptr);
            QQuickItem *eth = hRow->findChild<QQuickItem *>(QStringLiteral("statusNetEth"));
            QQuickItem *wifi = hRow->findChild<QQuickItem *>(QStringLiteral("statusNetWifi"));
            QQuickItem *slash = hRow->findChild<QQuickItem *>(QStringLiteral("statusNetOfflineSlash"));
            QVERIFY(eth && wifi && slash);
            // 1. Offline: wifi glyph dimmed with offline slash, eth hidden.
            network.refresh();
            QCOMPARE(network.kind(), Network::kindName(Network::Offline));
            QTRY_VERIFY(!eth->isVisible() && wifi->isVisible() && slash->isVisible());
            // 2. Wired: eth visible with ethPath, wifi hidden.
            QVERIFY(QDir().mkpath(sysNet + QStringLiteral("/eth0")));
            { QFile f(sysNet + QStringLiteral("/eth0/device")); QVERIFY(f.open(QIODevice::WriteOnly)); }
            { QFile f(sysNet + QStringLiteral("/eth0/operstate")); QVERIFY(f.open(QIODevice::WriteOnly)); f.write("up\n"); }
            network.refresh();
            QCOMPARE(network.kind(), Network::kindName(Network::Wired));
            QTRY_VERIFY(eth->isVisible() && !wifi->isVisible());
            QCOMPARE(eth->property("svgPath").toString(), nv.rootObject()->property("ethPath").toString());
            // 3. Wi-Fi: remove wired, add wlan0 -> wifi visible, eth & slash hidden.
            // With strength 0 (unknown while on Wi-Fi), all three arcs are lit (matching bar/qml/NetworkIcon.qml).
            QDir(sysNet + QStringLiteral("/eth0")).removeRecursively();
            QVERIFY(QDir().mkpath(sysNet + QStringLiteral("/wlan0/wireless")));
            { QFile f(sysNet + QStringLiteral("/wlan0/operstate")); QVERIFY(f.open(QIODevice::WriteOnly)); f.write("up\n"); }
            network.refresh();
            QCOMPARE(network.kind(), Network::kindName(Network::Wifi));
            QCOMPARE(network.strength(), 0);
            QTRY_VERIFY(!eth->isVisible() && wifi->isVisible() && !slash->isVisible());
            QVERIFY(wifi->property("arc1On").toBool());
            QVERIFY(wifi->property("arc2On").toBool());
            QVERIFY(wifi->property("arc3On").toBool());

            // 4. Wi-Fi strength steps (40 -> arc1 only; 80 -> all 3 arcs at >= 76) via FakeNm active AP.
            const QString apPath = fakeNm.addAp(QStringLiteral("StrengthTest"), 40, false);
            fakeNm.setProp(WIFIDEV, DEV, QStringLiteral("State"), 100u);
            fakeNm.setProp(WIFIDEV, WL, QStringLiteral("ActiveAccessPoint"), opath(apPath));
            QVERIFY(fakeSrvBus.registerService(NM));
            QTRY_VERIFY_WITH_TIMEOUT(nm.available(), 3000);
            QTRY_COMPARE_WITH_TIMEOUT(network.kind(), Network::kindName(Network::Wifi), 3000);
            QTRY_COMPARE_WITH_TIMEOUT(network.strength(), 40, 3000);
            QTRY_VERIFY(wifi->property("arc1On").toBool());
            QTRY_VERIFY(!wifi->property("arc2On").toBool());
            QTRY_VERIFY(!wifi->property("arc3On").toBool());
            fakeNm.setProp(apPath, APIF, QStringLiteral("Strength"), uchar(80));
            QTRY_COMPARE_WITH_TIMEOUT(network.strength(), 80, 3000);
            QTRY_VERIFY(wifi->property("arc1On").toBool());
            QTRY_VERIFY(wifi->property("arc2On").toBool());
            QTRY_VERIFY(wifi->property("arc3On").toBool());
        }
    }
};

QTEST_MAIN(DockStatusQmlTest)
#include "test_dockstatusqml.moc"
