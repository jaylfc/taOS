// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCoreApplication>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QSocketNotifier>
#include <QtQml>
#include <csignal>
#include <cstdio>
#include <unistd.h>

#include "desktopcli.h"
#include "desktopcontroller.h"
#include "desktopipc.h"
#include "desktopmanager.h"
#include "iconprovider.h"
#include "theme.h"
#include "thememanager.h"

static int g_sigPipe[2] = {-1, -1};
static void onSignal(int) { const char c = 1; const ssize_t r = write(g_sigPipe[1], &c, 1); (void)r; }

int main(int argc, char **argv) {
    QStringList args;
    for (int i = 0; i < argc; ++i) args << QString::fromLocal8Bit(argv[i]);
    const QString first = args.value(1);
    if (first == u"--version") { printf("taos-desktop-icons %s\n", TAOS_DESKTOP_ICONS_VERSION); return 0; }
    if (first == u"--help" || first == u"-h") { fputs(qPrintable(DesktopCli::usage()), stdout); return 0; }
    const bool desktop = args.size() == 1 || (first == u"run" && args.size() == 2);
    if (!desktop) {
        if (!DesktopCli::isCommand(first)) {
            fprintf(stderr, "taos-desktop-icons: unknown command '%s' (try --help)\n", qPrintable(first));
            return 2;
        }
        QCoreApplication cli(argc, argv);   // no display needed: the CLI works over ssh and from agents
        QString out, err;
        const int rc = DesktopCli::run(args.mid(1), &out, &err);
        fputs(qPrintable(out), stdout);
        fputs(qPrintable(err), stderr);
        return rc;
    }

    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "wayland");
    if (qEnvironmentVariableIsEmpty("QT_WAYLAND_SHELL_INTEGRATION")) qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
    QGuiApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("taos-desktop-icons"));
    app.setQuitOnLastWindowClosed(false);
    if (pipe(g_sigPipe) != 0) return 1;
    struct sigaction sa {};
    sa.sa_handler = onSignal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGTERM, &sa, nullptr);
    sigaction(SIGINT, &sa, nullptr);
    QSocketNotifier sigNotifier(g_sigPipe[0], QSocketNotifier::Read);
    QObject::connect(&sigNotifier, &QSocketNotifier::activated, &app, [&] { char c; const ssize_t r = read(g_sigPipe[0], &c, 1); (void)r; QCoreApplication::quit(); });

    Theme theme;
    ThemeManager::Options to;
    to.pinnedTheme = qEnvironmentVariable("TAOS_THEME");
    to.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
    to.reduceMotion = qEnvironmentVariable("TAOS_REDUCE_MOTION") == QLatin1String("1");
    ThemeManager themes(&theme, to);
    QString err;
    if (!themes.start(&err)) { fprintf(stderr, "taos-desktop-icons: theme error: %s\n", qPrintable(err)); return 1; }

    DesktopIconProvider::chooseTheme();
    DesktopController desk(DesktopController::Options{});
    qmlRegisterSingletonInstance("Taos.DesktopIcons", 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance("Taos.DesktopIcons", 1, 0, "Desk", &desk);
    QQmlEngine engine;
    engine.addImageProvider(QStringLiteral("desktopicon"), new DesktopIconProvider);
    DesktopManager mgr(&desk, &engine);
    DesktopIpc ipc([&desk](const QString &line, QString *reply) { return desk.handleCommand(line, reply); });
    if (!ipc.listen()) fprintf(stderr, "taos-desktop-icons: cannot listen on %s: agent verbs (menu-open, rename-begin) will not reach this desktop\n",
                               qPrintable(DesktopIpc::socketPath()));
    mgr.start();
    fprintf(stderr, "taos-desktop-icons %s layer=%s settings=%s folder=%s\n", TAOS_DESKTOP_ICONS_VERSION, qPrintable(mgr.layerName()),
            qPrintable(desk.liveSettings()->path()), qPrintable(DesktopItems::desktopDir()));
    return app.exec();
}
