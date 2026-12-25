// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-scene-shot: stills and films of the picture for people to look at. Nothing installs it.
//   taos-scene-shot WIDTHxHEIGHT OUT.png [--time T] [--seed N] [--feed FILE]
//   taos-scene-shot WIDTHxHEIGHT - --seconds S [...]   raw RGBA frames at 30 a second on stdout
#include "offscreen.h"
#include <QFile>
#include <QGuiApplication>
#include <cstdio>

int main(int argc, char **argv) {
    QGuiApplication app(argc, argv);
    QStringList args = app.arguments().mid(1);
    const auto option = [&args](const char *name, const QString &fallback) {
        const int i = args.indexOf(QLatin1String(name));
        if (i < 0 || i + 1 >= args.size()) return fallback;
        const QString value = args.at(i + 1);
        args.remove(i, 2);
        return value;
    };
    const double time = option("--time", "812").toDouble(), seconds = option("--seconds", "0").toDouble();
    const int seed = option("--seed", "7").toInt();
    const QString feedPath = option("--feed", QString());
    if (args.size() != 2) {
        fprintf(stderr, "usage: taos-scene-shot WIDTHxHEIGHT OUT.png|- [--time T] [--seed N] [--feed FILE] [--seconds S]\n");
        return 2;
    }
    const QSize size(args[0].section('x', 0, 0).toInt(), args[0].section('x', 1, 1).toInt());
    Offscreen screen;
    Scene::Core core;
    QString error;
    if (size.isEmpty() || !screen.create(&error) || !core.load(&error)) {
        fprintf(stderr, "taos-scene-shot: %s\n", qPrintable(error));
        return 1;
    }
    if (!feedPath.isEmpty()) {
        QFile f(feedPath);
        if (!f.open(QIODevice::ReadOnly) || !core.setFeed(f.readAll())) return 1;
    }
    if (args[1] != "-") return screen.render(core.render({time, size, seed, 1.0, false})).save(args[1]) ? 0 : 1;
    for (int i = 0; i < int(seconds * 30); ++i) {
        const QImage image = screen.render(core.render({time + i / 30.0, size, seed, 1.0, false}));
        if (fwrite(image.constBits(), 1, size_t(image.sizeInBytes()), stdout) != size_t(image.sizeInBytes())) return 1;
    }
    return 0;
}
