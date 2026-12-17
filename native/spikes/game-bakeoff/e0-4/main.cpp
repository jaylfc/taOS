// SPDX-License-Identifier: AGPL-3.0-or-later
// E0-4 spike entry point: loads qml/main.qml with the shared QML modules on
// the import path. Throwaway, excluded from the native build.
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QStringLiteral>

#ifdef TAOS_REPO_ROOT
# define TAOS_TOSTRING_(x) #x
# define TAOS_TOSTRING(x) TAOS_TOSTRING_(x)
static const char kTaosRepoRoot[] = TAOS_TOSTRING(TAOS_REPO_ROOT);
#endif

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    QQmlApplicationEngine engine;
#ifdef TAOS_REPO_ROOT
    engine.addImportPath(QString::fromLatin1(kTaosRepoRoot) + u"/qt/style");
    engine.addImportPath(QString::fromLatin1(kTaosRepoRoot) + u"/apps/common/qml");
#endif
    engine.load(QUrl::fromLocalFile(
        QString::fromLatin1(kTaosRepoRoot) +
        u"/native/spikes/game-bakeoff/e0-4/qml/main.qml"));
    if (engine.rootObjects().isEmpty()) {
        return -1;
    }
    return app.exec();
}
