// SPDX-License-Identifier: AGPL-3.0-or-later
// Dev tool, not a test: renders one of the bar's QML surfaces with FAKE data (a
// scripted NetworkManager and BlueZ on a private bus, a scripted sound server)
// and saves a PNG. Used to check the QML loads and to make labelled
// screenshots without any hardware.
//   qmlshot <net|bt|audio|display|bar|osd|system> out.png [--light] [--size 1920x1080] [--reduce-motion]
//   [--mock]: the made-up house of the approved picture, with the back button quick settings shows (mockscene.h)
//   net and audio: [--bt-error] (a Connect that fails for good, so the menu shows its error note)
//   display only: [--fixture two.json] [--confirm] [--xwayland] [--set-scale 1.1]
//   system only: [--sys menu|confirm|forcequit|error]; bar only: [--dock]
//   audio only: [--bt-output] [--pairing] [--ask] [--pkg <plugin package folder> --pkg-state <state.json>]
//     --pkg (not --plugin, which Qt takes for itself) installs the package into a temporary plugins folder and feeds its section the state from
//     the JSON file (no engine runs); the BlueZ device "05" then lists the plugin's first matcher UUID.
#include <QDBusConnection>
#include <QGuiApplication>
#include <QImage>
#include <QQmlContext>
#include <QQuickItem>
#include <QQuickView>
#include <QTimer>
#include <QtTest>
#include <QtQml>

#include <QDir>

#include "audio.h"
#include <QJsonDocument>
#include "pluginfaces.h"
#include "battery.h"
#include "brightness.h"
#include "bluezclient.h"
#include "clock.h"
#include "desktopview.h"
#include "displaycontroller.h"
#include "drmfixture.h"
#include "fakesway.h"
#include <QTemporaryDir>
#include "fakeaudio.h"
#include "fakebluez.h"
#include "fakenm.h"
#include "launcher.h"
#include "dockpresence.h"
#include "systemfake.h"
#include "menuhost.h"
#include "mockscene.h"
#include "network.h"
#include "nmclient.h"
#include "phoneshade.h"
#include "theme.h"
#include "thememanager.h"

using namespace Fx;

static void fakeSystemForShot(FakeSystem &sys) {
    sys.present = {"taos-settings", "taos-store", "taos-desktop-update", "taos-window", "taos-activity", "taos-dock",
                   "xdg-open", "systemctl", "loginctl", "taos-kwin-session"};
    sys.sessionNames = {"org.freedesktop.ScreenSaver"};
    for (const char *m : {"CanSuspend", "CanReboot", "CanPowerOff"}) sys.login1[m] = FakeSystem::says("yes");
    sys.login1["Suspend"] = FakeSystem::errs("org.freedesktop.DBus.Error.AccessDenied");
    sys.outputs["taos-desktop-update check"] = {0, R"({"state":"available","message":"","offer":{"build":12}})"};
    sys.outputs["taos-desktop-update status"] = {0, R"({"installed":"abcdef1","build":11})"};
    sys.openWindow(3, kFakePid, "plan-january.md", "Projects");
    sys.outputs["taos-window list --json"] = {0,
        R"([{"id":3,"app_id":"Projects","title":"plan-january.md","pid":5000001},)"
        R"({"id":4,"app_id":"Messages","title":"Messages","pid":5000002},)"
        R"({"id":5,"app_id":"Files","title":"Downloads","pid":5000003}])"};
    QFile xf(sys.deps().recentXbelPath);
    if (xf.open(QIODevice::WriteOnly))
        xf.write("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<xbel version=\"1.1\">"
                 "<bookmark href=\"file:///home/taos/plan-january.md\" modified=\"2026-12-28T12:00:00Z\"/></xbel>\n");
}

static void fillAudio(FakeAudioBackend &b) {
    AudioState &s = b.st;
    s.connected = true;
    AudioCard hda; hda.index = 1; hda.name = "alsa_card.pci-hda"; hda.description = "Built-in Audio"; hda.bus = "pci"; hda.vendor = "Intel Corporation";
    hda.activeProfile = "output:analog-stereo+input:analog-stereo";
    hda.profiles << prof("off", "Off", 0, 0, 0) << prof("output:analog-stereo+input:analog-stereo", "Analog Stereo Duplex", 1, 1, 6565)
                 << prof("output:hdmi-stereo", "Digital Stereo (HDMI) Output", 1, 0, 5900, true);
    AudioCard usb; usb.index = 2; usb.name = "alsa_card.usb-Jabra"; usb.description = "Jabra Evolve 40"; usb.bus = "usb";
    usb.activeProfile = "output:analog-stereo+input:mono-fallback";
    AudioCard bt; bt.index = 3; bt.name = "bluez_card.AA_BB_CC_00_00_05"; bt.description = "AirPods Pro"; bt.bus = "bluetooth"; bt.bluetooth = true;
    bt.activeProfile = "a2dp-sink";
    bt.profiles << prof("a2dp-sink", "High Fidelity Playback (A2DP Sink)", 1, 0, 40) << prof("headset-head-unit", "Headset Head Unit (HSP/HFP)", 1, 1, 30);
    AudioCard nv; nv.index = 4; nv.name = "alsa_card.pci-nvidia"; nv.description = "GA104 High Definition Audio Controller"; nv.bus = "pci"; nv.vendor = "NVIDIA Corporation"; nv.activeProfile = "off";
    nv.profiles << prof("off", "Off", 0, 0, 0) << prof("output:hdmi-stereo", "Digital Stereo (HDMI) Output", 1, 0, 5900, false)
                << prof("output:hdmi-stereo-extra1", "Digital Stereo (HDMI 2) Output", 1, 0, 5800, true)
                << prof("output:hdmi-stereo-extra2", "Digital Stereo (HDMI 3) Output", 1, 0, 5700, false)
                << prof("output:hdmi-stereo-extra3", "Digital Stereo (HDMI 4) Output", 1, 0, 5600, false);
    s.cards << hda << usb << bt << nv;
    AudioDevice sp = sink(1, "alsa_output.pci-hda", "Built-in Audio Analog Stereo", 1);
    sp.ports << AudioPort{"analog-output-speaker", "Speakers", "", 100, Avail::Yes} << AudioPort{"analog-output-headphones", "Headphones", "", 90, Avail::No}
             << AudioPort{"analog-output-lineout", "Line Out", "", 80, Avail::Yes};
    sp.activePort = "analog-output-speaker"; sp.volume = 41;
    AudioDevice u = sink(2, "alsa_output.usb-Jabra", "Jabra Evolve 40 Analog Stereo", 2); u.bus = "usb"; u.formFactor = "headset"; u.product = "Jabra Evolve 40";
    AudioDevice bd = sink(3, "bluez_output.AA_BB_CC_00_00_05.1", "AirPods Pro", 3); bd.bus = "bluetooth"; bd.formFactor = "headphone"; bd.volume = 72;
    s.sinks << sp << u << bd;
    s.defaultSink = "bluez_output.AA_BB_CC_00_00_05.1";
    AudioDevice mic = source(10, "alsa_input.pci-hda", "Built-in Audio Analog Stereo", 1);
    mic.ports << AudioPort{"analog-input-mic", "Microphone", "", 100, Avail::Yes} << AudioPort{"analog-input-front-mic", "Front Microphone", "", 90, Avail::No};
    mic.activePort = "analog-input-mic"; mic.volume = 66;
    AudioDevice um = source(11, "alsa_input.usb-Jabra", "Jabra Evolve 40 Mono", 2); um.bus = "usb"; um.formFactor = "headset"; um.product = "Jabra Evolve 40";
    s.sources << mic << um;
    s.defaultSource = "alsa_input.usb-Jabra";
}

int main(int argc, char **argv) {
    // --live: a real window on whatever compositor is running (for grim); otherwise offscreen, software, saved to a PNG.
    bool live = false;
    for (int i = 1; i < argc; ++i) live |= QByteArray(argv[i]) == "--live";
    if (!live) {
        qputenv("QT_QPA_PLATFORM", qgetenv("QT_QPA_PLATFORM").isEmpty() ? QByteArray("offscreen") : qgetenv("QT_QPA_PLATFORM"));
        if (qEnvironmentVariableIsEmpty("QT_QUICK_BACKEND")) qputenv("QT_QUICK_BACKEND", "software");
    }
    QGuiApplication app(argc, argv);
    const QStringList a = app.arguments();
    if (a.size() < 3) { fprintf(stderr, "usage: qmlshot net|audio|display|bar|osd out.png [--light] [--size WxH] [--safe-area L,T,R] [--reduce-motion]\n"); return 2; }
    const QString what = a.at(1), out = a.at(2);
    const bool light = a.contains("--light"), reduce = a.contains("--reduce-motion");
    QString fixture = QStringLiteral("owner.json");
    if (const int fi = a.indexOf("--fixture"); fi > 0 && fi + 1 < a.size()) fixture = a.at(fi + 1);
    QSize size(1920, 1080);
    const int si = a.indexOf("--size");
    if (si > 0 && si + 1 < a.size()) { const auto p = a.at(si + 1).split('x'); size = QSize(p.value(0).toInt(), p.value(1).toInt()); }
    const QString qmlDir = QStringLiteral(TAOS_BAR_QML_DIR);

    Theme theme;
    QString err;
    // The theme comes from TAOS_APPEARANCE (default: the person's file); --light pins the mode.
    ThemeManager::Options themeOpts;
    if (light) themeOpts.pinnedVariant = QStringLiteral("light");
    themeOpts.reduceMotion = reduce;
    themeOpts.transitionMs = 150;
    ThemeManager themes(&theme, themeOpts);
    if (!themes.start(&err)) {
        fprintf(stderr, "theme: %s\n", qPrintable(err));
        return 1;
    }
    PrivateBus bus;
    if (!bus.start()) { fprintf(stderr, "no dbus-daemon\n"); return 1; }
    auto fakeConn = bus.connect("fake"), clientConn = bus.connect("client");
    FakeNm nm(fakeConn);
    const bool mock = a.contains("--mock");
    if (mock) mockNetworks(nm);
    // --ask-off: one cable is the only connection and is being switched off. --port-states: one port off, one run elsewhere.
    const bool askOff = a.contains("--ask-off"), states = a.contains("--port-states");
    if (!mock) {
        nm.addWifi(askOff ? 30 : 100);
        nm.addEthernet(states ? 30 : 100, true, 1000, QStringLiteral("enp6s0"));
        if (!askOff) nm.addEthernet(states ? 10 : 20, states, states ? 1000 : 0, QStringLiteral("eno2"));
        if (states) nm.addSavedEthernet(QStringLiteral("Wired"), QStringLiteral("enp6s0"), false);
        const QString home = nm.addAp("Home", 80, true);
        nm.addAp("Neighbour", 55, true); nm.addAp("Cafe Open", 42, false); nm.addAp("Corner Shop", 20, true); nm.addAp("Guest", 71, false);
        if (!askOff) nm.objs[WIFIDEV][WL]["ActiveAccessPoint"] = opath(home);
        nm.addSaved("Home");
    }
    fakeConn.registerService("org.freedesktop.NetworkManager");
    auto fakeBzConn = bus.connect("fakebz");
    FakeBluez bz(fakeBzConn);
    if (mock) mockBluetooth(bz);
    else {
        bz.addDevice("01", "Keyboard K380", true, true, -50, 90);
        bz.addDevice("02", "Sony WH-1000XM4", true, false, -60, 70);
        bz.addDevice("03", "Pixel 8", false, false, -48);
        bz.addDevice("04", "JBL Flip 6", false, false, -66);
        bz.setKind("02", "audio-headphones", {UUID_A2DP_SINK, UUID_HFP});
        bz.setKind("04", "audio-card", {UUID_A2DP_SINK});
    }
    // A plugin, installed into a temporary folder (never the person's), with a hand-fed engine state.
    QTemporaryDir pluginDir;
    PluginRegistry::Paths pluginPaths{pluginDir.path() + "/plugins", pluginDir.path() + "/plugin-data", pluginDir.path() + "/plugins.json"};
    QString pluginUuid;
    if (const int pi = a.indexOf("--pkg"); pi > 0 && pi + 1 < a.size()) {
        PluginRegistry reg(pluginPaths);
        QString e;
        if (!reg.install(a.at(pi + 1), &e)) { fprintf(stderr, "plugin: %s\n", qPrintable(e)); return 1; }
        pluginUuid = reg.entries().value(0).manifest.match.uuids.value(0);
    }
    if (a.contains("--bt-output")) {  // a pair of earbuds, connected and playing (the card and sink are in fillAudio)
        bz.addDevice("05", "AirPods Pro", true, true, -40);
        QStringList uuids{UUID_A2DP_SINK, UUID_HFP};
        if (!pluginUuid.isEmpty()) uuids << pluginUuid;
        bz.setKind("05", "audio-headset", uuids, QStringLiteral("bluetooth:v004Cp2014d0B21"));
    }
    fakeBzConn.registerService("org.bluez");
    NmClient nmc(clientConn);
    nmc.setAddressReader([](const QString &) { return QStringLiteral("192.0.2.20"); });  // an example address
    BluezClient bzc(clientConn);
    FakeAudioBackend ab;
    if (mock) mockAudio(ab); else fillAudio(ab);
    Audio audio(&ab);
    MenuHost host(&nmc, &bzc, &audio);
    Clock clock; Battery battery; Launcher launcher; Network network;
    network.attachNm(&nmc);
    nmc.start(); bzc.start();
    // The desktop view item reads a private file, never the person's own.
    qputenv("TAOS_DESKTOP_CONFIG", QDir::tempPath().toUtf8() + "/qmlshot-desktop.json");
    static DesktopView desktopView;
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "DesktopView", &desktopView);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Themes", &themes);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Clock", &clock);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Network", &network);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Wifi", &nmc);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", &bzc);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", &host);
    PluginFaces plugins(pluginPaths, QDBusConnection(QStringLiteral("none")));
    if (const int si = a.indexOf("--pkg-state"); si > 0 && si + 1 < a.size() && !plugins.faces().isEmpty()) {
        QFile f(a.at(si + 1));
        if (!f.open(QIODevice::ReadOnly)) { fprintf(stderr, "no state file %s\n", qPrintable(a.at(si + 1))); return 1; }
        plugins.faces().first()->applyState(QJsonDocument::fromJson(f.readAll()).object().toVariantMap());
    }
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Plugins", &plugins);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Audio", &audio);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Battery", &battery);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Launcher", &launcher);
    // The system menu over fakes (systemfake.h): --sys menu|confirm|forcequit|error
    FakeSystem sys;
    const QString sysState = a.indexOf("--sys") > 0 ? a.value(a.indexOf("--sys") + 1) : QStringLiteral("menu");
    fakeSystemForShot(sys);
    SystemMenu systemMenu(sys.deps());
    systemMenu.refresh();
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "SystemMenu", &systemMenu);
    // --dock: a dock runs on the bar's output (FAKE-1), announced on the private bus as taos-dock does.
    auto dockConn = bus.connect("dock"), barConn = bus.connect("barclient");
    DockPresenceServer dockServer(dockConn);
    DockPresenceClient dockPresence(barConn);
    if (a.contains("--dock")) { dockServer.setActiveOutputs({QStringLiteral("FAKE-1")}); dockServer.start(); }
    dockPresence.start();
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "DockPresence", &dockPresence);

    // Display: a scripted compositor (the owner's ultrawide by default) and a fake /sys/class/drm.
    QTemporaryDir dispDir;
    FakeSway fakeSway;
    if (!fakeSway.load(QStringLiteral(TAOS_DISPLAY_FIXTURES "/") + fixture)) { fprintf(stderr, "no fixture %s\n", qPrintable(fixture)); return 1; }
    if (a.contains("--xwayland")) { QFile t(QStringLiteral(TAOS_DISPLAY_FIXTURES "/tree-xwayland.json")); if (t.open(QIODevice::ReadOnly)) fakeSway.tree = t.readAll(); }
    const QString drmRoot = dispDir.path() + "/drm";
    addConnector(drmRoot, "HDMI-A-1", "3840x1200\n3840x1200\n3840x2160\n", makeEdid(1043, 326));
    addConnector(drmRoot, "eDP-1", "1920x1080\n", makeEdid(294, 165));
    addConnector(drmRoot, "DP-2", "3840x2160\n2560x1440\n", makeEdid(597, 336));
    DisplayController display(&fakeSway, DisplayConfigFile(dispDir.path() + "/20-display.conf"), drmRoot);
    display.setSettleMs(0);
    display.refresh();
    if (const int ss = a.indexOf("--set-scale"); ss > 0 && ss + 1 < a.size() && !display.rawOutputs().isEmpty())
        display.setScale(display.rawOutputs().first().name, a.at(ss + 1).toDouble());
    if (a.contains("--confirm") && !display.rawOutputs().isEmpty()) {
        const DisplayOutput &o = display.rawOutputs().first();
        display.setRefresh(o.name, ratesAt(o, chooseNative(o).resolution).first());
    }
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Display", &display);
    Brightness brightness(
        [&brightness](const QString &, const QStringList &args, const Brightness::Done &done) {
            const QByteArray out = args.value(0) == QStringLiteral("-o")
                ? QByteArray("Output: 1 HDMI-A-1 uuid\n\tBrightness control: supported, set to 73% and dimming to 100%\n") : QByteArray();
            QTimer::singleShot(0, &brightness, [done, out] { done(true, out); });
        },
        dispDir.path() + "/nobacklight");
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Brightness", &brightness);

    PhoneShade shade;   // before the view: it must outlive what is drawn from it
    QQuickView v;
    // stand-in wallpaper: the real one sits behind the menu
    v.setColor(QColor(!mock ? "#2b3a55" : light ? "#fbc4a4" : "#5c251d"));
    v.setResizeMode(QQuickView::SizeRootObjectToView);
    const QString file = what == "net" || what == "bt" ? "NetMenu.qml" : what == "audio" ? "AudioMenu.qml" : what == "display" ? "DisplayMenu.qml" : what == "system" ? "SystemMenu.qml" : what == "osd" ? "Osd.qml" : "Bar.qml";
    if (what == "osd") size = QSize(260, 84);
    // --safe-area left,top,right: the phone's bar, with room for the camera hole and the round corners.
    const QStringList safe = a.indexOf("--safe-area") > 0 ? a.value(a.indexOf("--safe-area") + 1).split(',') : QStringList();
    // --shade-level 0|1|2: that bar with its pull-down panel, in a window as high as the screen.
    const bool withShade = what == "bar" && safe.size() == 3 && a.contains("--shade-level");
    if (withShade) {
        shade.setMetrics(64, size.height());
        shade.setLocked(false);
        shade.openTo(a.value(a.indexOf("--shade-level") + 1).toInt());
    } else if (what == "bar") size.setHeight(safe.size() == 3 ? 64 : 34);
    v.resize(size);
    QVariantMap phoneBar{{"barHeight", 64}, {"outputName", "FAKE-1"}, {"phoneProfile", true}, {"safeAreaLeft", safe.value(0).toInt()}, {"safeAreaTop", safe.value(1).toInt()}, {"safeAreaRight", safe.value(2).toInt()}};
    if (withShade) phoneBar.insert("shade", QVariant::fromValue(&shade));
    if (what == "net" || what == "bt" || what == "audio" || what == "display") v.setInitialProperties({{"barHeight", 34}, {"anchorRight", size.width() - 80.0}});
    else if (what == "system") v.setInitialProperties({{"barHeight", 34}, {"anchorLeft", true}, {"anchorX", 12.0}});
    else if (what == "bar" && safe.size() == 3)
        v.setInitialProperties(phoneBar);
    else if (what == "bar") v.setInitialProperties({{"barHeight", 34}, {"outputName", "FAKE-1"}});
    v.setSource(QUrl::fromLocalFile(qmlDir + "/" + (withShade ? QStringLiteral("PhoneBar.qml") : file)));
    if (v.status() != QQuickView::Ready) {
        for (const auto &e : v.errors()) fprintf(stderr, "qml: %s\n", qPrintable(e.toString()));
        return 1;
    }
    if (what == "audio") {
        host.setOpen(true, "audio");
        QTimer::singleShot(300, [&] { emit ab.meterLevel(0.55); });
        if (a.contains("--pairing")) v.rootObject()->setProperty("pairing", true);
    }
    if (what == "net" && askOff)
        QTimer::singleShot(400, &app, [&nmc] { nmc.setPortEnabled(QStringLiteral("enp6s0"), false); });
    if ((what == "audio" || what == "net") && a.contains("--ask"))
        QTimer::singleShot(200, [&] { emit bzc.agent()->requested(BluezAgent::Confirm, HCI + "/dev_04", QStringLiteral("482913")); });
    const bool btError = a.contains("--bt-error");
    if (btError) {
        bz.methods[DV + ".Connect"] = [&bz](const QDBusMessage &m) { bz.error(m, "org.bluez.Error.Failed"); };
        QTimer::singleShot(300, [&] { bzc.connectDevice(HCI + "/dev_02"); });
    }
    if (what == "system")
        QTimer::singleShot(500, &app, [&] {
            if (sysState == "confirm") systemMenu.requestConfirm("restart");
            if (sysState == "error") systemMenu.sleep();  // login1 refuses
            if (sysState == "forcequit") {
                v.rootObject()->setProperty("subview", "forcequit");
                systemMenu.refreshWindows();
                systemMenu.quitWindow(3);  // a fake window that stays open
            }
        });
    if (what == "net" || what == "bt") host.setOpen(true, "network");
    if (what == "bt")
        if (auto *body = v.rootObject()->findChild<QQuickItem *>(QStringLiteral("netMenuBody"))) body->setProperty("page", QStringLiteral("bt"));
    if (what == "display") host.setOpen(true, "display");
    if (mock)
        for (const char *name : {"netMenuBody", "audioMenuBody", "displayMenuBody"})
            if (auto *body = v.rootObject()->findChild<QQuickItem *>(QLatin1String(name))) body->setProperty("showBack", true);
    if (live) v.showFullScreen(); else v.show();
    if (!live)  // the offscreen pointer starts near the top left: move it away, so nothing is drawn hovered
        QTimer::singleShot(700, &app, [&] { QTest::mouseMove(&v, QPoint(size.width() / 2, size.height() - 1)); });
    if (what == "osd") QTimer::singleShot(100, [&] { QMetaObject::invokeMethod(static_cast<QObject *>(v.rootObject()), "flash", Q_ARG(QVariant, QString("volume")), Q_ARG(QVariant, 72), Q_ARG(QVariant, false)); });
    if (live) {
        QTimer::singleShot(12000, [&] { app.quit(); });  // long enough for grim; the caller captures
        return app.exec();
    }
    QTimer::singleShot(btError ? 4500 : 1400, [&] {  // the error comes after the client's second look
        const QImage img = v.grabWindow();
        if (!img.save(out)) { fprintf(stderr, "cannot save %s\n", qPrintable(out)); app.exit(1); return; }
        printf("saved %s (%dx%d)\n", qPrintable(out), img.width(), img.height());
        app.quit();
    });
    return app.exec();
}
