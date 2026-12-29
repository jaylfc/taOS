// SPDX-License-Identifier: AGPL-3.0-or-later
#include <LayerShellQt/Window>
#include <QCommandLineParser>
#include <QGuiApplication>
#include <QIcon>
#include <QQmlContext>
#include <QQmlEngine>
#include <QSocketNotifier>
#include <QtQml>
#include <csignal>
#include <cstdio>
#include <unistd.h>

#include "agentspanel.h"
#include "dockcli.h"
#include "dockipc.h"
#include "windowpreviews.h"
#include "windowpreviews_surface.h"
#include "dockcontroller.h"
#include "dockmanager.h"
#include "dockmetrics.h"
#include "iconprovider.h"
#include "limitspanel.h"
#include "limitswarn.h"
#include "livesources.h"
#include "pillclient.h"
#include "decisioncount.h"
#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "brightness.h"
#include "displayconfig.h"
#include "displaycontroller.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "pluginfaces.h"
#include "pluginregistry.h"
#include "pulsebackend.h"
#include "quicktools.h"
#include "swayrunner.h"
#include "theme.h"
#include "thememanager.h"
#include "toastsettings.h"
#include <QDBusConnection>

static int g_sigPipe[2] = {-1, -1};
static void onSignal(int) { const char c = 1; const ssize_t r = write(g_sigPipe[1], &c, 1); (void)r; }

int main(int argc, char **argv) {
    QStringList args;
    for (int i = 0; i < argc; ++i) args << QString::fromLocal8Bit(argv[i]);
    if (args.size() >= 2 && (args.at(1) == QLatin1String("--version"))) { printf("taos-dock %s\n", TAOS_DOCK_VERSION); return 0; }
    if (args.size() >= 2 && (args.at(1) == QLatin1String("--help") || args.at(1) == QLatin1String("-h"))) {
        printf("usage: taos-dock [run]\n"
               "       taos-dock get [key] | set <key> <value> | pin <id> | unpin <id> | list\n"
               "       taos-dock zones [--json]                       the four zones, in order, and their items\n"
               "       taos-dock zone show|hide <zone>                zones: system pinned open custom\n"
               "       taos-dock zone move <zone> <position>          0 is the first\n"
               "       taos-dock zone add <zone> <item> [position]    system: apps search overview notifications; custom: downloads clock\n"
               "       taos-dock zone remove <zone> <item>\n"
               "       taos-dock sections [--json]                    every section, the ones in the dock first, in order\n"
               "       taos-dock section add <id> [position] | remove <id> | move <id> <position> | reset | undo\n"
               "       taos-dock customise                            open Customise the dock on the running dock\n"
               "       taos-dock reveal | hide | toggle | focus | menu   (to the running dock; focus is for Super+D, menu opens the dock's own menu)\n"
               "       taos-dock preview size <px> | magnify <level> | end   show it on the running dock without writing it\n"
               "       taos-dock activate <key>                       click an item: system:search, custom:downloads, a desktop id, win:<id>\n"
               "       taos-dock limits [--json]                      what is left of each AI plan, as the running dock has it\n"
               "keys: position (bottom|left|right) attached autohide size (20..64, small, medium, large)\n"
               "      magnify (true|false|0..100) hideInTiling outputs (primary|all)\n"
               "      gap (0..24|default) zoneStyle (theme|pills|dividers|gaps) limitsStyle (rings|numbers|names)\n"
               "      previews (true|false) previewDelay (0..2000 ms)\n"
               "The setting is ~/.config/taos/dock.json; a running dock follows changes at once.\n");
        return 0;
    }
    if (args.size() >= 2 && DockCli::isCommand(args.at(1))) {
        QCoreApplication cli(argc, argv);
        QString out, err;
        const int rc = DockCli::run(args.mid(1), QString(), &out, &err);
        fputs(qPrintable(out), stdout);
        fputs(qPrintable(err), stderr);
        return rc;
    }
    if (args.size() >= 2 && DockIpc::isCommand(args.mid(1).join(QLatin1Char(' ')))) {   // reveal | hide | toggle | focus | menu | activate <key>
        QCoreApplication cli(argc, argv);
        QString e, said;
        const bool asks = args.at(1) == QLatin1String("limits");
        if (!DockIpc::send(args.mid(1).join(QLatin1Char(' ')), &e, QString(), asks ? &said : nullptr)) {
            fprintf(stderr, "taos-dock: %s\n", qPrintable(e));
            return 1;
        }
        fputs(qPrintable(said), stdout);
        return 0;
    }
    if (args.size() >= 2 && args.at(1) != QLatin1String("run")) {
        fprintf(stderr, "taos-dock: unknown command '%s' (try --help)\n", qPrintable(args.at(1)));
        return 2;
    }

    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "wayland");
    if (qEnvironmentVariableIsEmpty("QT_WAYLAND_SHELL_INTEGRATION")) qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
    QGuiApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("taos-dock"));
    app.setQuitOnLastWindowClosed(false);
    if (pipe(g_sigPipe) != 0) return 1;
    struct sigaction sa {};
    sa.sa_handler = onSignal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGTERM, &sa, nullptr);
    sigaction(SIGINT, &sa, nullptr);
    QSocketNotifier sigNotifier(g_sigPipe[0], QSocketNotifier::Read);
    QObject::connect(&sigNotifier, &QSocketNotifier::activated, &app, [&] { char c; const ssize_t r = read(g_sigPipe[0], &c, 1); (void)r; QCoreApplication::quit(); });

    const bool reduce = qEnvironmentVariable("TAOS_REDUCE_MOTION") == QLatin1String("1");
    Theme theme;
    ThemeManager::Options to;
    to.pinnedTheme = qEnvironmentVariable("TAOS_THEME");
    to.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
    to.reduceMotion = reduce;
    ThemeManager themes(&theme, to);
    QString err;
    if (!themes.start(&err)) { fprintf(stderr, "taos-dock: theme error: %s\n", qPrintable(err)); return 1; }

    DockController::Options o;
    o.engine = qEnvironmentVariable("TAOS_DOCK_ENGINE", QStringLiteral("auto"));
    DockController dock(o);
    // The zone items' live readouts (unknown is -1: no badge).
    DownloadsWatch downloads;
    dock.model()->setDownloads(downloads.count(), downloads.newest());
    QObject::connect(&downloads, &DownloadsWatch::changed, dock.model(), &DockModel::setDownloads);
    NotifyCountSource notifyCount;
    QObject::connect(&notifyCount, &NotifyCountSource::changed, dock.model(), &DockModel::setNotificationCount);
    if (qEnvironmentVariable("TAOS_DOCK_NOTIFY_COUNT") != QLatin1String("off")) notifyCount.start();
    DecisionCountSource *decisions = nullptr;
    if (qEnvironmentVariable("TAOS_DOCK_NOTIFY_COUNT") != QLatin1String("off")) decisions = DecisionCountSource::attach(dock.model(), &app);

    NmClient nm(QDBusConnection::systemBus());
    BluezClient bluez(QDBusConnection::systemBus());
    Network network;
    network.attachNm(&nm);
    nm.start();
    bluez.start();
    PulseBackend pulse;
    Audio audio(&pulse);
    MenuHost menuHost(&nm, &bluez, &audio);
    Battery battery;
    SwayMsg swayMsg;
    DisplayController display(&swayMsg, DisplayConfigFile());
    display.setSettleMs(400);
    PluginFaces plugins(PluginRegistry::Paths::defaults(), QDBusConnection::sessionBus());
    // Quick settings: the screen's brightness, the session (lock, person, programs) and Do Not Disturb.
    Brightness brightness;
    brightness.refresh();   // known before the panel first opens, so it does not jump
    QuickTools session(QDBusConnection::sessionBus());
    ToastSettings notifySettings;
    PillClient pill(QDBusConnection::sessionBus());
    dock.attachPill(&pill);
    if (decisions) QObject::connect(decisions, &DecisionCountSource::changed, &pill, &PillClient::setWaiting);  // the icon's count
    pill.start();
    DockMetrics metrics(QDBusConnection::sessionBus());
    dock.attachMetrics(&metrics);
    LimitsWarner limitsWarner(&metrics, QDBusConnection::sessionBus(), LimitsWarner::defaultPath());

    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Themes", &themes);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", &pill);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Metrics", &metrics);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &network);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Wifi", &nm);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &bluez);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &audio);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Battery", &battery);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Brightness", &brightness);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Brightness", &brightness);   // the display page
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Session", &session);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Notify", &notifySettings);
    // Shared bar singletons so QuickSettings.qml embeds NetMenuBody, AudioMenuBody and DisplayMenuBody directly.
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
    AgentsPanel agents(&dock, &metrics, QDBusConnection::sessionBus());
    QQmlEngine engine;
    engine.addImageProvider(QStringLiteral("dockicon"), new DockIconProvider(&theme));
    DockManager mgr(&dock, &engine, &theme, &pill, &metrics);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Agents", &agents);
    mgr.setAgentsPanel(&agents);
    LimitsPanel limits(&dock, &metrics, QDBusConnection::sessionBus());
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Limits", &limits);
    mgr.setLimitsPanel(&limits);
    WindowPreviews previews(&dock, QDBusConnection::sessionBus());
    QObject::connect(&dock, &DockController::agentsRequested, &previews, &WindowPreviews::dismiss);
    QObject::connect(&dock, &DockController::limitsRequested, &previews, &WindowPreviews::dismiss);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Previews", &previews);
    engine.addImageProvider(QStringLiteral("dockpreview"), new PreviewImages(previews.store()));
    PreviewSurface previewSurface(&previews, &dock, &engine, &theme);
    auto syncStatusSize = [&] {
        dock.setStatusIndicators(bluez.available() && bluez.powered(), battery.present());
    };
    QObject::connect(&bluez, &BluezClient::changed, &dock, syncStatusSize);
    QObject::connect(&battery, &Battery::changed, &dock, syncStatusSize);
    syncStatusSize();
    QObject::connect(&menuHost, &MenuHost::openRequested, &mgr,
                     [&](const QString &kind, const QString &output, qreal) { mgr.openQuickSettingsPage(kind, output); });
    DockIpc ipc;
    ipc.setAnswer([&limits](const QString &line, bool *ok) { return limits.report(line.endsWith(QLatin1String("--json")), ok); });
    if (!ipc.listen()) fprintf(stderr, "taos-dock: cannot listen on %s: Super+D will not work\n", qPrintable(DockIpc::socketPath()));
    QObject::connect(&ipc, &DockIpc::command, &dock, &DockController::handleCommand);
    dock.start();
    mgr.start();
    fprintf(stderr, "taos-dock %s engine=%s config=%s\n", TAOS_DOCK_VERSION, qPrintable(dock.engine()->name()), qPrintable(dock.settings()->path()));
    return app.exec();
}
