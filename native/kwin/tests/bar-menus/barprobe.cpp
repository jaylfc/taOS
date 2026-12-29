// SPDX-License-Identifier: AGPL-3.0-or-later
// The bar's menu side without a face, for test_bar_menus_kwin.py. One command a line on stdin:
//   state | press <serial> <row id> | verb <name> <uuid> | open | close | giveback | foreign on|off | lock on|off
// Each command is answered by one line of JSON: what the bar would draw, and the windows it knows.
#include <QCoreApplication>
#include <QDBusConnection>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSocketNotifier>
#include <cstdio>
#include <unistd.h>

#include "appmenucontroller.h"
#include "plasmawindows.h"

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    const QDBusConnection bus = QDBusConnection::sessionBus();
    WindowTracker windows(bus);
    MenuRegistrar registrar(bus, QString());
    AppMenuController menu(&windows, &registrar, bus);
    bool locked = false;
    menu.setLockProbe([&locked] { return locked; });
    PlasmaWindows actions;
    menu.setWindowActions(&actions);
    actions.start();
    registrar.start();
    registrar.setForeign(true);
    registrar.setActive(true);
    windows.start();

    const auto answer = [&](bool ok) {
        QJsonArray rows, list;
        for (int i = 0; i < menu.titles().size(); ++i) {
            menu.aboutToShow(i);
            rows.append(QJsonArray::fromVariantList(menu.rows(i)));
        }
        for (const TrackedWindow &w : windows.windows())
            list.append(QJsonObject{{"uuid", w.uuid}, {"pid", w.pid}, {"focused", w.focused}, {"location", w.location}});
        const QJsonObject o{{"ok", ok}, {"app", menu.appName()}, {"serial", menu.serial()},
                            {"titles", QJsonArray::fromStringList(menu.titles())}, {"rows", rows},
                            {"registrations", registrar.registrations().size()}, {"windows", list}};
        puts(QJsonDocument(o).toJson(QJsonDocument::Compact).constData());
        fflush(stdout);
    };

    QByteArray buffer;
    QSocketNotifier input(STDIN_FILENO, QSocketNotifier::Read);
    QObject::connect(&input, &QSocketNotifier::activated, &app, [&] {
        char chunk[512];
        const ssize_t n = read(STDIN_FILENO, chunk, sizeof chunk);
        if (n <= 0) {
            app.quit();
            return;
        }
        buffer.append(chunk, n);
        for (int end = buffer.indexOf('\n'); end >= 0; end = buffer.indexOf('\n')) {
            const QStringList w = QString::fromUtf8(buffer.left(end)).split(' ', Qt::SkipEmptyParts);
            buffer.remove(0, end + 1);
            bool ok = true;
            if (w.value(0) == "press") ok = menu.press(w.value(1).toInt(), w.value(2));
            else if (w.value(0) == "verb") windows.verb(w.value(1), w.value(2));
            else if (w.value(0) == "open") menu.setOpen(true);
            else if (w.value(0) == "close") menu.setOpen(false);
            else if (w.value(0) == "giveback") menu.giveBackFocus();
            else if (w.value(0) == "foreign") registrar.setForeign(w.value(1) == "on");
            else if (w.value(0) == "lock") {
                locked = w.value(1) == "on";
                menu.update();
            }
            answer(ok);
        }
    });
    return app.exec();
}
