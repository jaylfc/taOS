// SPDX-License-Identifier: AGPL-3.0-or-later
// Quick settings as the person meets it: the real QuickSettings.qml over fake NetworkManager, BlueZ, sound, screen
// and lock. Nothing here reaches the machine. TAOS_QS_SHOTS_DIR=<dir> also saves pictures of the states.
#include <QAccessible>
#include <QDBusConnection>
#include <QDir>
#include <QFile>
#include <QPainter>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QtTest>

#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "brightness.h"
#include "displayconfig.h"
#include "displaycontroller.h"
#include "dockcontroller.h"
#include "dockmanager.h"
#include "fakeaudio.h"
#include "fakebluez.h"
#include "fakenm.h"
#include "fakescreensaver.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "pluginfaces.h"
#include "pluginregistry.h"
#include "quickhost.h"
#include "quicktools.h"
#include "swayrunner.h"
#include "theme.h"
#include "thememanager.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

namespace {
struct NoSway : SwayRunner {
    Result run(const QStringList &) override { Result r; r.ok = false; return r; }
};

struct Setup {
    bool wifi = true;
    QStringList cables = {u"enp6s0"_s};   // the first one is connected
    bool bluetooth = true, headphones = true, muted = false, screen = true, screenshot = true;
    bool face = false;
    QString ssid = u"Lighthouse"_s, device = u"Headphones"_s, sinkName = u"Headphones"_s, gecos = u"Ada"_s;
};

QQuickItem *find(QQuickItem *i, const QString &name) {
    if (!i) return nullptr;
    if (i->objectName() == name) return i;
    for (QQuickItem *c : i->childItems())
        if (QQuickItem *hit = find(c, name)) return hit;
    return nullptr;
}
void texts(QQuickItem *i, QStringList &out) {
    if (!i || !i->isVisible()) return;
    const QVariant t = i->property("text");
    if (t.typeId() == QMetaType::QString && !t.toString().isEmpty()) out << t.toString();
    for (QQuickItem *c : i->childItems()) texts(c, out);
}

// One whole session around one panel.
struct World {
    Setup s;
    int sinkCard = -1;   // the sound card the output belongs to
    QTemporaryDir tmp;
    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    std::unique_ptr<DockController> dock;
    QStringList launched, commands;
    PrivateBus bus;
    std::unique_ptr<FakeNm> fakeNm;
    std::unique_ptr<FakeBluez> fakeBluez;
    FakeScreenSaver saver;
    std::unique_ptr<NmClient> nm;
    std::unique_ptr<BluezClient> bluez;
    std::unique_ptr<Network> network;
    FakeAudioBackend backend;
    std::unique_ptr<Audio> audio;
    std::unique_ptr<MenuHost> menuHost;
    std::unique_ptr<Battery> battery;
    NoSway sway;
    std::unique_ptr<DisplayController> display;
    std::unique_ptr<PluginFaces> plugins;
    std::unique_ptr<Brightness> brightness;
    std::unique_ptr<QuickTools> tools;
    std::unique_ptr<ToastSettings> notify;
    std::unique_ptr<QQmlEngine> engine;
    std::unique_ptr<QQuickView> view;
    QQuickItem *root = nullptr;

    bool start(const Setup &setup, const QSize &size = QSize(1280, 720)) {
        s = setup;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        themes = std::make_unique<ThemeManager>(&theme, to);
        if (!themes->start()) return false;
        DockController::Options opt;
        opt.engine = u"fake"_s;
        opt.configPath = tmp.path() + u"/dock.json"_s;   // never the person's own
        opt.modePath = tmp.path() + u"/desktop.json"_s;
        dock = std::make_unique<DockController>(opt);
        dock->setLauncherForTests([this](const QString &p, const QStringList &a) { launched << (p + u' ' + a.join(u' ')).trimmed(); });

        if (!bus.start()) return false;
        static int n = 0;
        ++n;
        // Each fake owns "/" on its connection, so each has its own.
        QDBusConnection srv = bus.connect(u"qs-nm%1"_s.arg(n)), btSrv = bus.connect(u"qs-bt%1"_s.arg(n)),
                        lockSrv = bus.connect(u"qs-lock%1"_s.arg(n)), cli = bus.connect(u"qs-cli%1"_s.arg(n));
        fakeNm = std::make_unique<FakeNm>(srv);
        if (s.wifi) {
            fakeNm->addWifi(30);
            const QString ap = fakeNm->addAp(s.ssid, 85, false);
            fakeNm->setProp(WIFIDEV, DEV, u"State"_s, 100u);
            fakeNm->setProp(WIFIDEV, WL, u"ActiveAccessPoint"_s, opath(ap));
        }
        for (int i = 0; i < s.cables.size(); ++i)
            fakeNm->addEthernet(i == 0 ? 100 : 20, i == 0, i == 0 ? 1000 : 0, s.cables.at(i));
        if (!srv.registerService(NM)) return false;
        fakeBluez = std::make_unique<FakeBluez>(btSrv, s.bluetooth);
        if (s.bluetooth && s.headphones) fakeBluez->addDevice(u"01"_s, s.device, true, true);
        if (!btSrv.registerService(u"org.bluez"_s)) return false;
        if (!lockSrv.registerObject(u"/org/freedesktop/ScreenSaver"_s, &saver,
                                QDBusConnection::ExportAllSlots | QDBusConnection::ExportAllSignals)
            || !lockSrv.registerService(u"org.freedesktop.ScreenSaver"_s)) return false;

        network = std::make_unique<Network>(tmp.path() + u"/netsys"_s);
        nm = std::make_unique<NmClient>(cli);
        nm->setAddressReader([](const QString &) { return u"192.0.2.20"_s; });
        network->attachNm(nm.get());
        nm->start();
        bluez = std::make_unique<BluezClient>(cli);
        bluez->start();
        backend.st.connected = true;
        AudioDevice sink = Fx::sink(1, u"out"_s, s.sinkName);
        sink.volume = 63;
        if (sinkCard >= 0) sink.card = sinkCard;
        sink.mute = s.muted;
        backend.st.sinks = {sink};
        backend.st.defaultSink = sink.name;
        audio = std::make_unique<Audio>(&backend);
        menuHost = std::make_unique<MenuHost>(nm.get(), bluez.get(), audio.get());
        battery = std::make_unique<Battery>(tmp.path() + u"/nobattery"_s);
        display = std::make_unique<DisplayController>(&sway, DisplayConfigFile(tmp.path() + u"/display.json"_s));
        plugins = std::make_unique<PluginFaces>(PluginRegistry::Paths::defaults(), cli);
        const bool screen = s.screen;
        brightness = std::make_unique<Brightness>(
            [this, screen](const QString &p, const QStringList &a, const Brightness::Done &done) {
                commands << p + u' ' + a.join(u' ');
                const QByteArray out = a.value(0) == u"-o"_s
                    ? QByteArray("Output: 1 eDP-1 uuid\n\tBrightness control: ")
                          + (screen ? "supported, set to 73% and dimming to 100%\n" : "unsupported\n")
                    : QByteArray();
                QTimer::singleShot(0, brightness.get(), [done, out] { done(true, out); });
            },
            tmp.path() + u"/nobacklight"_s);
        const bool shot = s.screenshot;
        if (s.face) {
            QImage picture(64, 64, QImage::Format_RGB32);
            picture.fill(Qt::red);
            if (!picture.save(tmp.path() + u"/.face"_s, "PNG")) return false;
        }
        tools = std::make_unique<QuickTools>(cli, QuickTools::Person{u"ada"_s, s.gecos, tmp.path(), tmp.path()},
                                             [shot](const QString &p) { return shot || p != u"spectacle"_s; });
        notify = std::make_unique<ToastSettings>(tmp.path() + u"/notifications.json"_s);

        for (const char *uri : {"Taos.Dock", "Taos.Bar", "Taos.QuickSettings"}) {
            qmlRegisterSingletonInstance(uri, 1, 0, "Theme", &theme);
            qmlRegisterSingletonInstance(uri, 1, 0, "Themes", themes.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Network", network.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Wifi", nm.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Bluetooth", bluez.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Audio", audio.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Battery", battery.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Brightness", brightness.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Session", tools.get());
            qmlRegisterSingletonInstance(uri, 1, 0, "Notify", notify.get());
        }
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock.get());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        static QuickHost host;
        host.setCloseMenu([this] { if (dock) dock->closeMenu(); });
        host.setRunCommand([this](const QString &p, const QStringList &a) { if (dock) dock->runCommand(p, a); });
        qmlRegisterSingletonInstance("Taos.QuickSettings", 1, 0, "Host", &host);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Host", &host);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Display", display.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Brightness", brightness.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", menuHost.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Plugins", plugins.get());

        engine = std::make_unique<QQmlEngine>();
        view = std::make_unique<QQuickView>(engine.get(), nullptr);
        view->setColor(Qt::transparent);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->setInitialProperties({{u"anchorX"_s, size.width() / 2}, {u"anchorY"_s, size.height() - 20},
                                    {u"edge"_s, u"bottom"_s}});
        view->resize(size);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_QUICKSETTINGS_QML_DIR "/QuickSettings.qml")));
        if (!view->errors().isEmpty()) { qWarning() << view->errors(); return false; }
        root = view->rootObject();
        view->show();
        QTest::qWait(350);   // the fakes answer over D-Bus
        return true;
    }
    QQuickItem *item(const QString &name) const { return find(root, name); }
    bool shows(const QString &name) const { QQuickItem *i = item(name); return i && i->isVisible(); }
    bool press(const QString &name) {
        QQuickItem *i = item(name);
        if (!i || !i->isVisible() || !i->isEnabled()) return false;
        i->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(view.get(), Qt::Key_Space);
        QTest::qWait(150);
        return true;
    }
    QStringList said() const { QStringList out; texts(root, out); return out; }
    QString all() const { return said().join(u" | "_s); }
};
}   // namespace

class QuickSettingsTest : public QObject {
    Q_OBJECT
private slots:
    void escapeAndAClickOutsideClose_data();   // these three in quicksettings_overlay.inc
    void escapeAndAClickOutsideClose();
    void askingASecondTimeCloses();
    void theDockStaysWhileItIsOpen_data();
    void theDockStaysWhileItIsOpen();
    void fourTilesTwoByTwo() {
        World w;
        QVERIFY(w.start({}));
        const QStringList tiles{u"tile-wifi"_s, u"tile-ethernet"_s, u"tile-bluetooth"_s, u"tile-sound"_s};
        for (const QString &t : tiles) QVERIFY2(w.shows(t), qPrintable(t));
        auto at = [&](int i) { return w.item(tiles.at(i))->mapToScene(QPointF()); };
        QCOMPARE(at(0).y(), at(1).y());
        QCOMPARE(at(2).y(), at(3).y());
        QCOMPARE(at(0).x(), at(2).x());
        QCOMPARE(w.item(tiles.at(0))->width(), 176.0);
        QCOMPARE(w.item(tiles.at(0))->height(), 62.0);
        QVERIFY2(w.all().contains(u"Lighthouse"_s) && w.all().contains(u"Headphones"_s) && w.all().contains(u"Connected"_s), qPrintable(w.all()));
        QVERIFY2(!w.all().contains(u"192.0.2"_s), qPrintable(w.all()));   // the address belongs to the page
    }
    void twoCablePortsAreCounted() {
        World w;
        Setup s;
        s.cables = {u"enp6s0"_s, u"eno2"_s};
        QVERIFY(w.start(s));
        QVERIFY2(w.all().contains(u"1 of 2 ports"_s), qPrintable(w.all()));
        QVERIFY(w.press(u"tile-ethernet-toggle"_s));
        QCOMPARE(w.root->property("subpage").toString(), u"net"_s);
        QTRY_VERIFY(w.item(u"portSwitch-enp6s0"_s) && w.item(u"portSwitch-eno2"_s));   // the page lists each
    }
    void absentHardwareHasNoTile() {
        World w;
        Setup s;
        s.cables = {};
        s.bluetooth = false;
        QVERIFY(w.start(s));
        QVERIFY(w.shows(u"tile-wifi"_s) && w.shows(u"tile-sound"_s));
        QVERIFY(!w.shows(u"tile-ethernet"_s));
        QVERIFY(!w.shows(u"tile-bluetooth"_s));
        QCOMPARE(w.item(u"tile-wifi"_s)->mapToScene(QPointF()).y(), w.item(u"tile-sound"_s)->mapToScene(QPointF()).y());
    }
    void anOddTileTakesTheRow() {
        World w;
        Setup s;
        s.cables = {};
        QVERIFY(w.start(s));
        QVERIFY(w.shows(u"tile-sound"_s));
        QCOMPARE(w.item(u"tile-sound"_s)->width(), 360.0);
    }
    void theOnlyConnectionAsksFirst() {
        World w;
        Setup s;
        s.wifi = false;
        QVERIFY(w.start(s));
        QVERIFY(w.press(u"tile-ethernet-toggle"_s));
        QVERIFY(w.shows(u"ethernetCancel"_s) && w.shows(u"ethernetConfirm"_s));
        QVERIFY(w.press(u"ethernetCancel"_s));
        QVERIFY(!w.shows(u"ethernetConfirm"_s));
        QVERIFY(w.nm->ethernetConnected());
        QVERIFY(w.press(u"tile-ethernet-toggle"_s));
        QVERIFY(w.press(u"ethernetConfirm"_s));
        QTRY_VERIFY(!w.nm->ethernetConnected());
    }
    void thickSlidersAndBrightness() {
        World w;
        QVERIFY(w.start({}));
        QTRY_VERIFY(w.shows(u"brightness-slider"_s));
        QQuickItem *b = w.item(u"brightness-slider"_s), *v = w.item(u"volume-slider"_s);
        QVERIFY(v);
        for (QQuickItem *i : {b, v}) { QCOMPARE(i->width(), 360.0); QCOMPARE(i->height(), 38.0); }
        QVERIFY2(w.all().contains(u"73 %"_s) && w.all().contains(u"63 %"_s), qPrintable(w.all()));
        b->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(w.view.get(), Qt::Key_Right);
        QTRY_VERIFY(w.commands.contains(u"kscreen-doctor output.eDP-1.brightness.78"_s));
        v->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(w.view.get(), Qt::Key_Left);
        QCOMPARE(w.audio->percent(), 58);
        QTest::mouseClick(w.view.get(), Qt::LeftButton, {}, v->mapToScene(QPointF(90, 19)).toPoint());
        QCOMPARE(w.audio->percent(), 25);
    }
    void noBrightnessWhenTheScreenCannot() {
        World w;
        Setup s;
        s.screen = false;
        QVERIFY(w.start(s));
        QVERIFY(w.item(u"brightness-slider"_s));
        QVERIFY(!w.shows(u"brightness-slider"_s));
    }
    void mutedSaysSo() {
        World w;
        Setup s;
        s.muted = true;
        QVERIFY(w.start(s));
        QVERIFY2(w.all().contains(u"Muted"_s), qPrintable(w.all()));
        QVERIFY(w.press(u"tile-sound-toggle"_s));
        QVERIFY(!w.audio->muted());
    }
    void buttonsDoWhatTheySay() {
        World w;
        QVERIFY(w.start({}));
        QVERIFY(w.press(u"action-quiet"_s));
        QVERIFY(w.notify->dnd());
        QVERIFY(w.item(u"action-quiet"_s)->property("on").toBool());
        ToastSettings elsewhere(w.notify->path(), false);   // Settings turns it off again
        QVERIFY(elsewhere.set(u"dnd"_s, false));
        QTRY_VERIFY(!w.item(u"action-quiet"_s)->property("on").toBool());
        QVERIFY(w.item(u"action-dark"_s)->property("on").toBool());
        QVERIFY(w.press(u"action-dark"_s));
        QCOMPARE(w.theme.variant(), u"light"_s);
        QVERIFY(w.press(u"action-screenshot"_s));
        QVERIFY(w.press(u"action-display"_s));
        QVERIFY2(w.launched.contains(u"spectacle"_s) && w.launched.contains(u"taos-settings --section display"_s),
                 qPrintable(w.launched.join(u", "_s)));
    }
    void noDeadScreenshotButton() {
        World w;
        Setup s;
        s.screenshot = false;
        QVERIFY(w.start(s));
        QVERIFY(w.shows(u"action-quiet"_s));
        QVERIFY(!w.shows(u"action-screenshot"_s));
    }
    void bottomLine() {
        World w;
        QVERIFY(w.start({}));
        QTRY_VERIFY2(w.all().contains(u"Ada"_s), qPrintable(w.all()));
        for (const QString &n : {u"foot-settings"_s, u"foot-lock"_s, u"foot-power"_s}) QVERIFY2(w.shows(n), qPrintable(n));
        QVERIFY(w.press(u"foot-lock"_s));
        QVERIFY(w.launched.contains(u"loginctl lock-session"_s));
        QVERIFY(w.press(u"foot-power"_s));
        QVERIFY(w.press(u"power-reboot"_s));
        QVERIFY2(!w.launched.contains(u"systemctl reboot"_s), "one press must not restart");
        QVERIFY(w.press(u"power-reboot"_s));
        QVERIFY(w.launched.contains(u"systemctl reboot"_s));
    }
    void lockedShowsNothingPersonal() {
        World w;
        Setup s;
        s.cables = {u"enp6s0"_s};
        QVERIFY(w.start(s));
        QTRY_VERIFY2(w.all().contains(u"Ada"_s), qPrintable(w.all()));
        w.root->setProperty("subpage", u"net"_s);
        w.saver.active = true;
        emit w.saver.ActiveChanged(true);
        QTRY_VERIFY(w.tools->locked());
        QTRY_COMPARE(w.root->property("subpage").toString(), QString());
        const QString seen = w.all();
        for (const QString &secret : {u"Ada"_s, u"Lighthouse"_s, u"Headphones"_s, u"192.0.2"_s})
            QVERIFY2(!seen.contains(secret), qPrintable(seen));
        QVERIFY(!w.shows(u"tile-wifi-open"_s));
        // No screenshot (it hangs on a locked session), settings or power choices at the lock screen.
        for (const QString &n : {u"action-screenshot"_s, u"foot-settings"_s, u"foot-power"_s, u"power-reboot"_s})
            QVERIFY2(!w.shows(n), qPrintable(n));
    }
    void everyKeyboardStopHasAName() {
        World w;
        QVERIFY(w.start({}));
        QVERIFY(w.press(u"foot-power"_s));
        QSet<QQuickItem *> seen;
        QStringList names;
        w.root->forceActiveFocus(Qt::TabFocusReason);
        for (int i = 0; i < 60; ++i) {
            QTest::keyClick(w.view.get(), Qt::Key_Tab);
            QQuickItem *f = w.view->activeFocusItem();
            QVERIFY(f);
            if (seen.contains(f)) break;
            seen.insert(f);
            QAccessibleInterface *a = QAccessible::queryAccessibleInterface(f);
            QVERIFY2(a && !a->text(QAccessible::Name).isEmpty(), qPrintable(u"no name: "_s + f->objectName()));
            names << a->text(QAccessible::Name);
        }
        // 4 tiles and their arrows, 2 sliders, 4 buttons, 3 foot keys, 3 power choices
        QVERIFY2(names.size() >= 20, qPrintable(names.join(u" | "_s)));
        QVERIFY2(names.contains(u"Brightness"_s) && names.contains(u"Power menu"_s), qPrintable(names.join(u" | "_s)));
    }
    void thePersonsPictureIsDrawn() {
        World w;
        Setup s;
        s.face = true;
        QVERIFY(w.start(s));
        QTRY_VERIFY(w.shows(u"foot-face"_s));
        QTest::qWait(150);
        QQuickItem *face = w.item(u"foot-face"_s);
        const QColor middle = w.view->grabWindow().pixelColor(face->mapToScene(QPointF(15, 15)).toPoint());
        QCOMPARE(middle, QColor(Qt::red));
    }
    void longNamesStayInside() {
        World w;
        Setup s;
        s.ssid = u"The Very Long Network Name Of The House At The End"_s;
        s.device = s.sinkName = u"Studio Reference Headphones Mark Four Wireless Edition"_s;
        s.gecos = u"Alexandria Bartholomew Montgomery-Featherstonehaugh the Third"_s;
        QVERIFY(w.start(s));
        const QRectF panel = w.item(u"glassPanel"_s)->mapRectToScene(w.item(u"glassPanel"_s)->boundingRect());
        for (const QString &n : {u"tile-wifi-subtitle"_s, u"tile-bluetooth-subtitle"_s, u"tile-sound-subtitle"_s, u"foot-name"_s, u"foot-power"_s}) {
            QQuickItem *i = w.item(n);
            QVERIFY2(i, qPrintable(n));
            QVERIFY2(panel.contains(i->mapRectToScene(i->boundingRect())), qPrintable(n));
        }
    }
    void networkAndBluetoothAreTwoPages();
    void rowsAreTilesAndTheChosenOneIsMarked();
    void soundHasThickSlidersWithMute();
    void aCardsModesAreOneSegmentedControl();
    void displayPageHasBrightnessOnlyWhenTheScreenCan();
    void everyStopOnThePagesHasAName();
    void pictures();
};

#include "quicksettings_pages.inc"
#include "quicksettings_shots.inc"

#include "quicksettings_overlay.inc"

QTEST_MAIN(QuickSettingsTest)
#include "test_quicksettings.moc"
