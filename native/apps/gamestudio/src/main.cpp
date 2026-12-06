// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-gamestudio: Game Studio. runQmlApp gives it the shared theme, single instance and the desktop session; the
// studio object over the taos-game engine is registered before the window loads. Projects live in $TAOS_GAME_DIR
// or the person's own data folder, never in the repository.
#include "gamestudio.h"
#include "taosqt/qmlapp.h"

int main(int argc, char *argv[])
{
    Taos::Game::registerGameStudioQml();
    return Taos::runQmlApp(argc, argv, {QStringLiteral("my.taos.gamestudio"), QStringLiteral("Game Studio"), QStringLiteral("0.1")},
                           QUrl(QStringLiteral("qrc:/my.taos.gamestudio/Main.qml")));
}
