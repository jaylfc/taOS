// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-setup: the first-run setup wizard (first-run setup slice 1).
//
//   taos-setup            the Qt app (the desktop and phone layouts)
//   taos-setup --tui      the text fallback for machines with no display
//
// The QML app is built by taos_add_native_app (QML_MAIN); this main only
// dispatches --tui to the text wizard (tuiMain in taos-setup-tui.cpp) and
// otherwise runs the QML app through Taos::runQmlApp.
#include <QString>
#include <QStringList>

#include "taosqt/qmlapp.h"

int tuiMain(int argc, char *argv[]);

int main(int argc, char *argv[])
{
    for (int i = 1; i < argc; ++i) {
        if (QString::fromLocal8Bit(argv[i]) == QLatin1String("--tui"))
            return tuiMain(argc, argv);
    }
    // Fix round item 3: the session launches taos-setup --fullscreen at first graphical login while first-run is
    // incomplete (marker-gated in taos-shell-session). The QML reads --fullscreen from the command line and sets
    // the window visibility; this main just passes the argument through to the QML engine.
    return Taos::runQmlApp(argc, argv,
        {QStringLiteral("my.taos.setup"), QStringLiteral("taOS Setup"), QStringLiteral("0.1")},
        QUrl(QStringLiteral("qrc:/my.taos.setup/Main.qml")));
}