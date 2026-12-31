// SPDX-License-Identifier: AGPL-3.0-or-later
#include <LayerShellQt/Window>
#include <QCommandLineParser>
#include <QGuiApplication>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickItem>
#include <QProcess>
#include <QQuickView>
#include <QDBusConnection>
#include <QSocketNotifier>
#include <QScreen>
#include <QStandardPaths>
#include <QTimer>
#include <QtQml>
#include <csignal>
#include <memory>
#include <cstdio>
#include <unistd.h>

#include "desktopview.h"
#include "dockpresence.h"
#include "barmanager.h"
#include "barshell.h"
#include "audio.h"
#include "baripc.h"
#include "soundengine.h"
#include "toastsettings.h"
#include "battery.h"
#include "brightness.h"
#include "pulsebackend.h"
#include "clock.h"
#include "displaycontroller.h"
#include "kscreenrunner.h"
#include "outputwatcher.h"
#include "bluezclient.h"
#include "pluginfaces.h"
#include "dialoghost.h"
#include "focuskey.h"
#include "applaunch.h"
#include "glassregion.h"
#include "lockwatch.h"
#include "pairingcontroller.h"
#include "launcher.h"
#include "systemmenu.h"
#include "menuhost.h"
#include "nmclient.h"
#include "network.h"
#include "phoneshade.h"
#include "quickhost.h"
#include "quickswitch.h"
#include "quicktools.h"
#include "registerquicksettings.h"
#include "theme.h"
#include "thememanager.h"
#include "workspaces.h"

static int g_sigPipe[2] = {-1, -1};
static void onSignal(int) {
    const char c = 1;
    const ssize_t r = write(g_sigPipe[1], &c, 1);
    (void)r;
}

int main(int argc, char **argv) {
    QStringList args;
    for (int i = 0; i < argc; ++i) args << QString::fromLocal8Bit(argv[i]);

    // `taos-bar volume up|down|mute|mic-mute` (also `taos-bar mic-mute`, `sound`, `menu`, `status`, `prefs`): hand it
    // to the running bar, print the answer and leave.
    if (args.size() >= 2 && QStringList{"volume", "sound", "mic-mute", "menu", "status", "prefs"}.contains(args.at(1))) {
        QCoreApplication cli(argc, argv);
        QString msg;
        const int rc = BarIpc::send(args.mid(1), QString(), &msg);
        if (rc != 0) fprintf(stderr, "taos-bar: %s\n", qPrintable(msg));
        else if (msg.size() > 3) printf("%s\n", qPrintable(msg.mid(3)));
        return rc;
    }

    QCoreApplication::setApplicationName(QStringLiteral("taos-bar"));
    QCoreApplication::setApplicationVersion(QStringLiteral(TAOS_BAR_VERSION));

    QCommandLineParser p;
    p.setApplicationDescription(QStringLiteral("taOS status bar"));
    p.addHelpOption();
    QCommandLineOption optVersion(QStringLiteral("version"), QStringLiteral("Print the version and exit."));
    QCommandLineOption optHeight(QStringLiteral("height"), QStringLiteral("Bar height in logical px; overrides the theme (default: the theme's layout.barHeight, 40)."), QStringLiteral("N"), QStringLiteral("40"));
    QCommandLineOption optVariant(QStringLiteral("variant"), QStringLiteral("Theme variant: dark, light or auto; overrides appearance.json (env TAOS_THEME_VARIANT)."), QStringLiteral("dark|light|auto"));
    QCommandLineOption optLauncher(QStringLiteral("launcher-cmd"), QStringLiteral("Command run by the taOS button (default foot)."), QStringLiteral("cmd"), QStringLiteral("foot"));
    QCommandLineOption optOutput(QStringLiteral("output"), QStringLiteral("Only show the bar on this output."), QStringLiteral("name"));
    QCommandLineOption optTheme(QStringLiteral("theme"), QStringLiteral("Theme id; overrides the person's choice in appearance.json."), QStringLiteral("id"));
    QCommandLineOption optReduce(QStringLiteral("reduce-motion"), QStringLiteral("No animations (env TAOS_REDUCE_MOTION=1)."));
    QCommandLineOption optSeconds(QStringLiteral("seconds"), QStringLiteral("Show seconds in the clock."));
    QCommandLineOption opt12h(QStringLiteral("12h"), QStringLiteral("Use a 12 hour clock."));
    QCommandLineOption optSafeArea(QStringLiteral("safe-area"), QStringLiteral("Safe area \"left,top,right[,scale]\" in logical px (env TAOS_BAR_SAFE_AREA)."), QStringLiteral("area"));
    p.addOptions({optVersion, optHeight, optVariant, optLauncher, optOutput, optTheme, optReduce, optSeconds, opt12h, optSafeArea});
    if (!p.parse(args)) {
        fprintf(stderr, "taos-bar: %s\n", qPrintable(p.errorText()));
        return 2;
    }
    if (p.isSet(optVersion)) {
        printf("taos-bar %s\n", TAOS_BAR_VERSION);
        return 0;
    }
    if (p.isSet(QStringLiteral("help"))) {
        printf("%s", qPrintable(p.helpText()));
        return 0;
    }
    bool okH = false;
    const int height = p.value(optHeight).toInt(&okH);
    if (!okH || height < 16 || height > 200) {
        fprintf(stderr, "taos-bar: --height must be a number between 16 and 200\n");
        return 2;
    }
    QString variant = p.isSet(optVariant) ? p.value(optVariant) : qEnvironmentVariable("TAOS_THEME_VARIANT");
    if (!variant.isEmpty() && !AppearanceFile::validMode(variant)) {
        fprintf(stderr, "taos-bar: variant must be dark, light or auto, got '%s'\n", qPrintable(variant));
        return 2;
    }
    const bool reduce = p.isSet(optReduce) || qEnvironmentVariable("TAOS_REDUCE_MOTION") == QLatin1String("1");

    const QString safeAreaArg = p.isSet(optSafeArea) ? p.value(optSafeArea) : qEnvironmentVariable("TAOS_BAR_SAFE_AREA");
    QMargins safeArea;
    qreal safeAreaRefScale = 2.0;
    if (!safeAreaArg.isEmpty() && !BarManager::parseSafeArea(safeAreaArg, &safeArea, &safeAreaRefScale))
        fprintf(stderr, "taos-bar: safe area must be \"left,top,right\" or \"left,top,right,scale\" with whole numbers from 0 to 400 (scale 0.5 to 8), got '%s'\n", qPrintable(safeAreaArg));

    // A bar is a layer surface on a Wayland compositor; nothing else is meaningful.
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "wayland");
    if (qEnvironmentVariableIsEmpty("QT_WAYLAND_SHELL_INTEGRATION")) qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");

    QGuiApplication app(argc, argv);
    app.setQuitOnLastWindowClosed(false);

    if (pipe(g_sigPipe) != 0) return 1;
    struct sigaction sa {};
    sa.sa_handler = onSignal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGTERM, &sa, nullptr);
    sigaction(SIGINT, &sa, nullptr);
    QSocketNotifier sigNotifier(g_sigPipe[0], QSocketNotifier::Read);
    QObject::connect(&sigNotifier, &QSocketNotifier::activated, &app, [&] {
        char c;
        const ssize_t r = read(g_sigPipe[0], &c, 1);
        (void)r;
        QCoreApplication::quit();
    });

    Theme theme;
    ThemeManager::Options themeOpts;
    themeOpts.pinnedTheme = p.isSet(optTheme) ? p.value(optTheme) : qEnvironmentVariable("TAOS_THEME");
    themeOpts.pinnedVariant = variant;
    themeOpts.reduceMotion = reduce;
    ThemeManager themes(&theme, themeOpts);
    {
        QString err;
        if (!themes.start(&err)) {
            fprintf(stderr, "taos-bar: theme error: %s\n", qPrintable(err));
            return 1;
        }
        for (const auto &r : themes.catalog().refused())
            fprintf(stderr, "taos-bar: theme '%s' refused: %s\n", qPrintable(r.id), qPrintable(r.message));
    }

    Clock clock;
    clock.setShowSeconds(p.isSet(optSeconds));
    clock.setUse24Hour(!p.isSet(opt12h));
    // The system bus in the session; TAOS_BAR_DBUS_ADDRESS points both clients at another bus (tests, demos).
    QDBusConnection netBus = QDBusConnection::systemBus();
    if (!qEnvironmentVariableIsEmpty("TAOS_BAR_DBUS_ADDRESS"))
        netBus = QDBusConnection::connectToBus(qEnvironmentVariable("TAOS_BAR_DBUS_ADDRESS"), QStringLiteral("taos-bar-net"));
    NmClient nm(netBus);
    BluezClient bluez(netBus);
    // The sound server: TAOS_BAR_PULSE_SERVER (tests, demos) or the user's default.
    PulseBackend pulse(qEnvironmentVariable("TAOS_BAR_PULSE_SERVER"));
    Audio audio(&pulse);
    MenuHost menuHost(&nm, &bluez, &audio);
    // System sounds: the person's own volume changes (keys, wheel, slider) play feedback, and `taos-bar sound <event>` plays the others.
    SoundSettings soundSettings;
    SoundCatalog soundCatalog;
    SoundEngine sounds(&pulse, &soundSettings, &soundCatalog);
    QObject::connect(&audio, &Audio::personChangedVolume, &sounds, &SoundEngine::volumeChangedByPerson);
    // Do Not Disturb (the `dnd` key of the toast settings, followed live) and the lock screen (KWin's
    // org.freedesktop.ScreenSaver). Both probes read a value already in memory: a key press never waits on D-Bus.
    ToastSettings toastSettings;
    Taos::Pairing::LockWatch lockWatch(QDBusConnection::sessionBus());
    lockWatch.start();
    sounds.setProbes([&toastSettings] { return toastSettings.dnd(); },
                     [&lockWatch] { return lockWatch.locked(); });
    BarIpc ipc(&audio);
    ipc.setSounds(&sounds);
    if (!ipc.listen()) fprintf(stderr, "taos-bar: cannot listen on %s: volume keys will not work\n", qPrintable(ipc.path()));
    Network network;
    network.attachNm(&nm);
    nm.start();
    bluez.start();
    Battery battery;
    Launcher launcher;
    launcher.setCommand(p.value(optLauncher));
    SystemMenu systemMenu;
    systemMenu.refresh();

    // Display: native mode and scale per output. Only meaningful under sway (SWAYSOCK); elsewhere the item hides itself.
    SwayMsg swayMsg;
    auto displayRunner = makeOutputsRunner();
    DisplayController display(displayRunner.get(), DisplayConfigFile());
    display.setSettleMs(400);
    OutputWatcher outputWatcher;
    const bool haveSway = !qEnvironmentVariableIsEmpty("SWAYSOCK");
    Workspaces workspaces(&swayMsg);
    if (haveSway) workspaces.start();
    DesktopView desktopView;   // the shared desktop view setting (icons or overview), see common/desktopview.h
    DockPresenceClient dockPresence(QDBusConnection::sessionBus());
    dockPresence.start();
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "DesktopView", &desktopView);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "DockPresence", &dockPresence);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Workspaces", &workspaces);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Display", &display);
    Brightness brightness;   // the display menu's slider; it reads when the menu opens
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Brightness", &brightness);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Themes", &themes);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Clock", &clock);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Network", &network);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Wifi", &nm);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", &bluez);
    // Plugins this person installed (~/.local/share/taos/plugins): their declarative sections in the sound menu.
    PluginFaces plugins(PluginRegistry::Paths::defaults(), QDBusConnection::sessionBus());
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Plugins", &plugins);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", &menuHost);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Audio", &audio);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Battery", &battery);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Launcher", &launcher);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "SystemMenu", &systemMenu);

    // The focused window's app and menus in the bar. The phone shows none of it.
    std::unique_ptr<BarShell> shell;
    if (!GlassRegion::isPhoneProfile()) {
        shell = std::make_unique<BarShell>(&lockWatch, &menuHost);
        shell->registerQml();
        ipc.setMenuCommands([&shell](const QStringList &words) { return shell->command(words); });
    }

    BarManager::Options o;
    o.height = height;
    o.heightPinned = p.isSet(optHeight);
    o.safeArea = safeArea;
    o.safeAreaRefScale = safeAreaRefScale;
    o.theme = &theme;
    o.trayUrl = QStringLiteral("qrc:/taos/bar/qml/Tray.qml");
    o.onlyOutput = p.value(optOutput);
    o.qmlUrl = QStringLiteral("qrc:/taos/bar/qml/Bar.qml");
    o.phoneQmlUrl = QStringLiteral("qrc:/taos/bar/qml/PhoneBar.qml");
    o.networkMenuUrl = QStringLiteral("qrc:/taos/bar/qml/NetMenu.qml");
    o.audioMenuUrl = QStringLiteral("qrc:/taos/bar/qml/AudioMenu.qml");
    o.displayMenuUrl = QStringLiteral("qrc:/taos/bar/qml/DisplayMenu.qml");
    o.systemMenuUrl = QStringLiteral("qrc:/taos/bar/qml/SystemMenu.qml");
    o.osdUrl = QStringLiteral("qrc:/taos/bar/qml/Osd.qml");
    o.appMenuUrl = QStringLiteral("qrc:/taos/bar/qml/AppMenuPopup.qml");
    o.host = &menuHost;
    o.dockPresence = &dockPresence;
    // What the phone's pull-down panel switches; before mgr, whose QML reads it.
    std::unique_ptr<QuickTools> quickTools;
    std::unique_ptr<QuickHost> quickHost;
    std::unique_ptr<AutoRotation> rotation;
    std::unique_ptr<NightLight> nightLight;
    BarManager mgr(o);
    if (GlassRegion::isPhoneProfile()) {
        quickTools = std::make_unique<QuickTools>(QDBusConnection::sessionBus());
        quickHost = std::make_unique<QuickHost>();
        quickHost->setCloseMenu([&mgr] { for (QQuickView *v : mgr.bars()) if (PhoneShade *s = mgr.shadeOf(v)) s->close(); });
        quickHost->setRunCommand([](const QString &program, const QStringList &args) {
            QProcess p;
            p.setProgram(program);
            p.setArguments(args);
            p.setProcessEnvironment(taos::cleanAppEnvironment(QProcessEnvironment::systemEnvironment()));
            if (!p.startDetached()) fprintf(stderr, "taos-bar: %s did not start\n", qPrintable(program));
        });
        rotation = std::make_unique<AutoRotation>();
        nightLight = std::make_unique<NightLight>();
        registerQuickSettings(mgr.engine(), &theme, &themes, &network, &nm, &bluez, &audio, &battery,
                              &display, &plugins, &brightness, quickTools.get(), &toastSettings, &menuHost,
                              quickHost.get(), rotation.get(), nightLight.get());
    }

    fprintf(stderr, "taos-bar %s outputs=%s theme=%s/%s source=%s height=%d reduce-motion=%d\n", TAOS_BAR_VERSION,
            qPrintable(mgr.describeOutputs()), qPrintable(theme.id()), qPrintable(theme.variant()),
            qPrintable(theme.source()), height, int(theme.reduceMotion()));
    QObject::connect(&audio, &Audio::flash, &mgr, &BarManager::showOsd);
    mgr.setLocked(lockWatch.locked());
    QObject::connect(&lockWatch, &Taos::Pairing::LockWatch::lockedChanged, &mgr, &BarManager::setLocked);
    mgr.start();
    if (shell) shell->attach(&mgr);
    if (haveSway) {
        // Session start and every monitor event: native mode, saved or recommended scale. A mode change that
        // nobody has confirmed yet (first run of a monitor) goes through the Keep this setting? dialog.
        DisplayController::ApplyOptions applyOpts;
        applyOpts.unsaved = DisplayController::ApplyOptions::Trial;
        auto applyNow = [&] {
            if (display.trialActive()) return;  // our own change is waiting for an answer
            const auto rep = display.applyAll(applyOpts);
            for (const QString &e : rep.errors) fprintf(stderr, "taos-bar: display: %s\n", qPrintable(e));
            if (display.trialActive() && !menuHost.isOpen())
                if (QScreen *sc = QGuiApplication::primaryScreen())
                    emit menuHost.openRequested(QStringLiteral("display"), display.trialOutput().isEmpty() ? sc->name() : display.trialOutput(), sc->geometry().width() - 40);
        };
        QObject::connect(&outputWatcher, &OutputWatcher::outputsChanged, &app, applyNow);
        // The question must stay on screen until answered: if something closed the menu, bring it back.
        QObject::connect(&menuHost, &MenuHost::openChanged, &app, [&] {
            if (display.trialActive() && !menuHost.isOpen())
                QTimer::singleShot(50, &app, [&] {
                    if (display.trialActive() && !menuHost.isOpen())
                        if (QScreen *sc = QGuiApplication::primaryScreen())
                            emit menuHost.openRequested(QStringLiteral("display"), display.trialOutput(), sc->geometry().width() - 40);
                });
        });
        // After an answer, the next monitor that still waits gets its turn.
        QObject::connect(&display, &DisplayController::trialChanged, &app, [&] {
            if (!display.trialActive()) QTimer::singleShot(400, &app, applyNow);
        });
        display.refresh();
        applyNow();
        outputWatcher.start();
    }
    // A small device asking to pair: its QR code appears on the main screen (native/shell/pairing). Nothing is
    // shown while the desktop is locked, and there is no IPC verb for it.
    Taos::Pairing::PairingController::Options pairOpts;
    pairOpts.runtimeDir = qEnvironmentVariable("XDG_RUNTIME_DIR");
    Taos::Pairing::PairingController pairing(pairOpts);
    Taos::Pairing::registerQmlTypes();
    Taos::Pairing::DialogHost pairDialog(&pairing, mgr.engine(), [](QQuickView *v, QScreen *s) {
        auto *w = LayerShellQt::Window::get(v);
        if (!w) return;
#ifdef TAOS_LSQ_NEW_WINDOW_API
        w->setScreen(s);
        w->setDesiredSize(v->size());
#else
        Q_UNUSED(s)
#endif
        w->setLayer(LayerShellQt::Window::LayerOverlay);
        w->setScope(QStringLiteral("taos-pairing"));
        w->setAnchors({});  // no edge: the compositor centres it
        w->setExclusiveZone(0);
        // KWin hands an on-demand surface the keyboard as soon as it appears, so it starts with none.
        w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityNone);
#ifdef TAOS_LSQ_NEW_WINDOW_API
        // The card changes height (scanned, approved, expired): say so, or it stays off centre.
        if (QQuickItem *card = v->rootObject()) {
            auto resize = [v, w, card] {
                w->setDesiredSize(QSizeF(card->width(), card->height()).toSize());
                v->requestUpdate();
            };
            QObject::connect(card, &QQuickItem::widthChanged, v, resize);
            QObject::connect(card, &QQuickItem::heightChanged, v, resize);
        }
#endif
    }, [](QQuickView *v) {
        if (auto *w = LayerShellQt::Window::get(v))
            w->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityOnDemand);
        v->requestUpdate();  // the change goes out with the next frame
    });
    Taos::Pairing::FocusKey focusKey(QDBusConnection::sessionBus());
    QObject::connect(&focusKey, &Taos::Pairing::FocusKey::pressed, &pairDialog, &Taos::Pairing::DialogHost::takeKeyboard);
    QObject::connect(&lockWatch, &Taos::Pairing::LockWatch::lockedChanged, &pairing, &Taos::Pairing::PairingController::setLocked);
    // The phone profile switches it off: nothing is asked, shown or bound.
    if (qEnvironmentVariable("TAOS_DEVICE_PAIRING") != QLatin1String("off")) {
        focusKey.start();
        pairing.start();
    }
    // Screenshots and demos: TAOS_BAR_OPEN_MENU=network|audio|display|system opens that menu once the bar is up.
    const QString openMenu = qEnvironmentVariable("TAOS_BAR_OPEN_MENU");
    if (!openMenu.isEmpty())
        QTimer::singleShot(2000, &app, [&] {
            if (QScreen *s = QGuiApplication::primaryScreen()) {
                const qreal anchor = openMenu == QLatin1String("system") ? 12.0 : s->geometry().width() - 40.0;
                emit menuHost.openRequested(openMenu, s->name(), anchor);
            }
        });
    return app.exec();
}
