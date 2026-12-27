// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-scene-shot: stills and films of the picture for people to look at. Nothing installs it.
//   taos-scene-shot WIDTHxHEIGHT OUT.png [--time T] [--seed N] [--feed FILE]
//   [--readings FILE] [--cpu one|cores|off]   what the machines measure, for the beams
//   [--readable all|names|none] [--shown 0..1]   what a card may say; the clock, the counts and the words at the beams
//   taos-scene-shot WIDTHxHEIGHT - --seconds S [...]   raw RGBA frames at 30 a second on stdout
//   taos-scene-shot WIDTHxHEIGHT measure [--frames N] [...]   what one frame costs the graphics chip
#include "offscreen.h"
#include <QDateTime>
#include <QFile>
#include <QGuiApplication>
#include <QLocale>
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
    const int frames = option("--frames", "300").toInt();
    const int seed = option("--seed", "7").toInt();
    const QString feedPath = option("--feed", QString()), readingsPath = option("--readings", QString());
    const QString readable = option("--readable", feedPath.isEmpty() ? "none" : "all");
    const double shown = option("--shown", "0").toDouble();
    const QString cpu = option("--cpu", "one");
    const auto frame = [&](Scene::Core &core, double at, QSize size) {
        Scene::Request request{at, size, seed, 1.0, false};
        request.readable = readable;
        request.shown = shown;
        request.beams = {{"cpu", cpu}};
        const QDateTime now = QDateTime::currentDateTime();
        request.clockTime = QLocale().toString(now.time(), QLocale::ShortFormat);
        request.clockDate = QLocale().toString(now.date(), QStringLiteral("dddd d MMMM"));
        return core.render(request);
    };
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
    if (!readingsPath.isEmpty()) {
        QFile f(readingsPath);
        if (!f.open(QIODevice::ReadOnly) || !core.setReadings(f.readAll())) return 1;
    }
    if (args[1] == "measure") {
        double wall = 0;
        const double gpu = screen.measure(frame(core, time, size), qMax(1, frames), &wall);
        printf("%s: graphics chip %.3f ms, clock %.3f ms a frame\n", qPrintable(screen.device()), gpu, wall);
        return 0;
    }
    if (args[1] != "-") return screen.render(frame(core, time, size)).save(args[1]) ? 0 : 1;
    for (int i = 0; i < int(seconds * 30); ++i) {
        const QImage image = screen.render(frame(core, time + i / 30.0, size));
        if (fwrite(image.constBits(), 1, size_t(image.sizeInBytes()), stdout) != size_t(image.sizeInBytes())) return 1;
    }
    return 0;
}
