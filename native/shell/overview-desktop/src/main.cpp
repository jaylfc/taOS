// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-overview-desktop: the overview desktop (a themed widget board on the desktop layer) and its command
// line. With no arguments (or `run`) it is the session component; anything else is the CLI (see cli.h).
#include <QDir>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QSocketNotifier>
#include <QtQml>
#include <csignal>
#include <cstdio>
#include <unistd.h>

#include "cli.h"
#include "services.h"
#include "shortcut.h"
#include "surfaces.h"

static int g_sigPipe[2] = {-1, -1};
static void onSignal(int) {
    const char c = 1;
    const ssize_t r = write(g_sigPipe[1], &c, 1);
    (void)r;
}

static QString runtimeDir() {
    const QString r = qEnvironmentVariable("XDG_RUNTIME_DIR");
    return r.isEmpty() ? QDir::tempPath() : r;
}

int main(int argc, char **argv) {
    QStringList args;
    for (int i = 1; i < argc; ++i) args << QString::fromLocal8Bit(argv[i]);
    {
        const int rc = OverviewCli::run(args, runtimeDir());
        if (rc >= 0) return rc;
    }

    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "wayland");
    if (qEnvironmentVariableIsEmpty("QT_WAYLAND_SHELL_INTEGRATION")) qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
    QGuiApplication app(argc, argv);
    QCoreApplication::setApplicationName(QStringLiteral("taos-overview-desktop"));
    app.setQuitOnLastWindowClosed(false);

    if (pipe(g_sigPipe) != 0) return 1;
    struct sigaction sa {};
    sa.sa_handler = onSignal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGTERM, &sa, nullptr);
    sigaction(SIGINT, &sa, nullptr);
    QSocketNotifier sigNotifier(g_sigPipe[0], QSocketNotifier::Read);
    QObject::connect(&sigNotifier, &QSocketNotifier::activated, &app, [] {
        char c;
        const ssize_t r = read(g_sigPipe[0], &c, 1);
        (void)r;
        QCoreApplication::quit();
    });

    BoardServices::Options so;
    so.runtimeDir = runtimeDir();
    so.theme = qEnvironmentVariable("TAOS_THEME");
    so.variant = qEnvironmentVariable("TAOS_THEME_VARIANT");
    so.reduceMotion = qEnvironmentVariable("TAOS_REDUCE_MOTION") == QLatin1String("1");
    BoardServices svc(so);
    {
        QString err;
        if (!svc.startTheme(&err)) {
            fprintf(stderr, "taos-overview-desktop: theme error: %s\n", qPrintable(err));
            return 1;
        }
    }
    svc.registerQml();
    DesktopView &view = svc.view;

    QQmlEngine engine;
    Surfaces surfaces(&engine, QUrl(QStringLiteral("qrc:/taos/overview-desktop/qml/Board.qml")));

    auto apply = [&] {
        const bool on = view.overview();
        svc.setActive(on);
        surfaces.setShown(on);
    };
    QObject::connect(&view, &DesktopView::modeChanged, &app, apply);
    apply();

    GlobalShortcut key;
    QObject::connect(&key, &GlobalShortcut::pressed, &view, [&] { view.toggle(); });
    {
        QString err;
        if (!key.registerKey(&err)) fprintf(stderr, "taos-overview-desktop: Meta+Alt+O not registered: %s\n", qPrintable(err));
    }
    fprintf(stderr, "taos-overview-desktop: started, view %s\n", qPrintable(view.mode()));
    const int rc = app.exec();
    surfaces.setShown(false);
    return rc;
}
