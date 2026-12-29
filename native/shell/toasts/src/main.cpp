// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-toasts: the toast surface of the native desktop. Shows what taos-notifyd hands it (and, later, the
// controller's own notifications), lets the person answer in place, and follows ~/.config/taos/notifications.json.
#include <QDBusConnection>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QSocketNotifier>
#include <QtQml>
#include <csignal>
#include <cstdio>
#include <unistd.h>

#include "dockpresence.h"
#include "notifydlink.h"
#include "theme.h"
#include "thememanager.h"
#include "toastcli.h"
#include "toastcontroller.h"
#include "toastipc.h"
#include "toastmanager.h"
#include "toastmodel.h"
#include "toastsettings.h"

static int g_sig[2] = {-1, -1};
static void onSignal(int) { const char c = 1; const ssize_t r = write(g_sig[1], &c, 1); (void)r; }

int main(int argc, char **argv)
{
    QStringList args;
    for (int i = 0; i < argc; ++i)
        args << QString::fromLocal8Bit(argv[i]);
    const QString first = args.value(1);
    if (first == QLatin1String("--version")) {
        printf("taos-toasts %s\n", TAOS_TOASTS_VERSION);
        return 0;
    }
    if (first == QLatin1String("--help") || first == QLatin1String("-h")) {
        printf("usage: taos-toasts [run]\n"
               "       taos-toasts get [key] | set <key> <value> | mute <app> | unmute <app> | dnd [on|off] | apps\n"
               "       taos-toasts focus                             (to the running surface: keyboard and the newest card)\n"
               "keys: position (top-right|top-left|bottom-right|bottom-left) timeout (2-60 s) maxVisible (1-8) dnd (on|off)\n"
               "      outputs (primary|all)\n"
               "The setting is ~/.config/taos/notifications.json ($TAOS_TOASTS_CONFIG); a running taos-toasts follows it.\n");
        return 0;
    }
    if (ToastIpc::isCommand(first)) {   // focus: to the running surface (the key, an agent, or a script)
        QCoreApplication cli(argc, argv);
        QString e;
        if (!ToastIpc::send(first, &e)) { fprintf(stderr, "taos-toasts: %s\n", qPrintable(e)); return 1; }
        return 0;
    }
    if (ToastCli::isCommand(first)) {
        QCoreApplication cli(argc, argv);
        QString out, err;
        const int rc = ToastCli::run(args.mid(1), QString(), &out, &err);
        fputs(qPrintable(out), stdout);
        fputs(qPrintable(err), stderr);
        return rc;
    }
    if (!first.isEmpty() && first != QLatin1String("run")) {
        fprintf(stderr, "taos-toasts: unknown command '%s' (try --help)\n", qPrintable(first));
        return 2;
    }

    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM"))
        qputenv("QT_QPA_PLATFORM", "wayland");
    if (qEnvironmentVariableIsEmpty("QT_WAYLAND_SHELL_INTEGRATION"))
        qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
    QGuiApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("taos-toasts"));
    app.setQuitOnLastWindowClosed(false);
    if (pipe(g_sig) != 0)
        return 1;
    struct sigaction sa {};
    sa.sa_handler = onSignal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGTERM, &sa, nullptr);
    sigaction(SIGINT, &sa, nullptr);
    QSocketNotifier sn(g_sig[0], QSocketNotifier::Read);
    QObject::connect(&sn, &QSocketNotifier::activated, &app, [] { QCoreApplication::quit(); });

    Theme theme;
    ThemeManager::Options to;
    to.pinnedTheme = qEnvironmentVariable("TAOS_THEME");
    to.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
    to.reduceMotion = qEnvironmentVariable("TAOS_REDUCE_MOTION") == QLatin1String("1");
    ThemeManager themes(&theme, to);
    QString err;
    if (!themes.start(&err)) {
        fprintf(stderr, "taos-toasts: theme error: %s\n", qPrintable(err));
        return 1;
    }

    ToastSettings settings;
    ToastModel model(&settings);
    QObject::connect(&model, &ToastModel::appSeen, &settings, [&settings](const QString &k, const QString &n) { settings.noteApp(k, n); });
    ToastController ctl(&model, &settings);
    qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Toasts", &ctl);
    QQmlEngine engine;
    engine.addImageProvider(QStringLiteral("toasticon"), new ToastIconProvider);

    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected()) {
        fprintf(stderr, "taos-toasts: no session bus\n");
        return 1; // the supervisor retries
    }
    NotifydLink link(bus, &model);
    QObject::connect(&link, &NotifydLink::registeredChanged, &app, [](bool on) {
        fprintf(stderr, "taos-toasts: %s\n", on ? "showing taos-notifyd's notifications" : "taos-notifyd went away; waiting for it");
    });
    link.start();
    DockPresenceClient dockPresence(bus);
    dockPresence.start();
    ToastManager mgr(&ctl, &settings, &engine, &dockPresence);
    mgr.start();
    // The keyboard way (`taos-toasts focus`, its key, or an agent): a running instance listens and focuses the cards.
    ToastIpc ipc;
    if (!ipc.listen())
        fprintf(stderr, "taos-toasts: cannot listen on %s: the focus key will not work\n", qPrintable(ToastIpc::socketPath()));
    QObject::connect(&ipc, &ToastIpc::command, &ctl, [&ctl, &mgr](const QString &cmd) {
        if (cmd.startsWith(QLatin1String("open "))) {
            const quint32 id = cmd.section(QLatin1Char(' '), 1, 1).toUInt();
            const QString out = cmd.section(QLatin1Char(' '), 2);
            mgr.openCard(id, out);
        } else {
            ctl.requestFocus();
        }
    });
    fprintf(stderr, "taos-toasts %s config=%s\n", TAOS_TOASTS_VERSION, qPrintable(settings.path()));
    return app.exec();
}
