// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QGuiApplication>
#include <QQmlEngine>
#include <QtQml>
#include <cstdio>

#include "glass.h"
#include "host.h"
#include "ipc.h"
#include "menu.h"
#include "theme.h"
#include "thememanager.h"

using namespace taos::powermenu;

static const char *kUsage =
    "usage: taos-power-menu show | hide | status\n"
    "  show     open the menu and stay until it is closed. Exit 3: the screen is locked, or the lock gave no answer\n"
    "  hide     close it, also one that is still opening\n"
    "  status   print {\"open\":true} while the menu is on the screen, else {\"open\":false}\n";

static QString statusText(bool open) { return open ? QStringLiteral("{\"open\":true}") : QStringLiteral("{\"open\":false}"); }

static int fail(const QString &why) {
    fprintf(stderr, "taos-power-menu: %s\n", qPrintable(why));
    return 1;
}

// hide, status, and a show that finds a menu already there.
static int client(const QString &dir, const QString &word) {
    QString reply;
    const Sent s = send(dir, word, &reply);
    if (s == Sent::Failed) return fail(QStringLiteral("the menu does not answer"));
    if (word == QLatin1String("status")) printf("%s\n", qPrintable(s == Sent::NoMenu ? statusText(false) : reply.mid(3)));
    return 0;
}

int main(int argc, char **argv) {
    const QString word = argc == 2 ? QString::fromLocal8Bit(argv[1]) : QString();
    if (word == QLatin1String("--help") || word == QLatin1String("-h")) { fputs(kUsage, stdout); return 0; }
    if (word != QLatin1String("show") && word != QLatin1String("hide") && word != QLatin1String("status")) { fputs(kUsage, stderr); return 2; }
    const QString dir = runtimeDir();
    if (dir.isEmpty()) return fail(QStringLiteral("XDG_RUNTIME_DIR is not set"));
    if (word != QLatin1String("show")) return client(dir, word);

    Server server;
    bool taken = false;
    QString err;
    if (!server.take(dir, &taken, &err)) return taken ? client(dir, word) : fail(err);

    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "wayland");
    if (qEnvironmentVariableIsEmpty("QT_WAYLAND_SHELL_INTEGRATION")) qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
    QCoreApplication::setApplicationName(QStringLiteral("taos-power-menu"));
    QGuiApplication app(argc, argv);
    app.setQuitOnLastWindowClosed(false);

    Menu::Options o;
    if (const QString cmd = qEnvironmentVariable("TAOS_POWER_MENU_CMD"); !cmd.isEmpty()) o.command = cmd;
    Menu menu(QDBusConnection::sessionBus(), o);
    QObject::connect(&menu, &Menu::ended, &app, [](int code) { QCoreApplication::exit(code); }, Qt::QueuedConnection);

    // The socket comes before the theme and the QML, so that a hide which overtakes the window is heard.
    const bool listening = server.listen(dir, [&menu](const QString &w) {
        if (w == QLatin1String("status")) return QStringLiteral("ok ") + statusText(menu.isOpen());
        if (w == QLatin1String("hide")) menu.close();
        else if (w != QLatin1String("show")) return QStringLiteral("error: unknown command");
        return QStringLiteral("ok");
    }, &err);
    if (!listening) return fail(err);
    menu.show();

    Theme theme;
    ThemeManager themes(&theme, ThemeManager::Options{});
    if (!themes.start(&err)) return fail(QStringLiteral("theme: ") + err);
    Style style(&theme);
    qmlRegisterSingletonInstance("Taos.PowerMenu", 1, 0, "Style", &style);
    qmlRegisterSingletonInstance("Taos.PowerMenu", 1, 0, "Power", &menu);
    QQmlEngine qml;
    Host host(&qml, &menu);
    if (!host.load(&err)) return fail(QStringLiteral("qml: ") + err);
    return app.exec();
}
