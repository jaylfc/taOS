// SPDX-License-Identifier: AGPL-3.0-or-later
// Throwaway spike program for game-bakeoff E0-3.
// Built standalone with Qt 6 + QtWebEngine; not part of any taOS build.
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QWebEngineProfile>
#include <QStandardPaths>

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    QWebEngineProfile::defaultProfile()->setCachePath(
        QStandardPaths::writableLocation(QStandardPaths::CacheLocation));
    QQmlApplicationEngine engine;
    engine.load(QUrl(QStringLiteral("viewer.qml")));
    if (engine.rootObjects().isEmpty())
        return -1;
    return app.exec();
}