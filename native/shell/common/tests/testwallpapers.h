// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDir>
#include <QFile>
#include <QTemporaryDir>

// A wallpaper tree in a temporary folder: neural (the default), dune and fjord, each with and without the name.
struct TestWallpapers {
    QTemporaryDir dir;
    QString path() const { return dir.path(); }
    TestWallpapers() {
        QByteArray index = "{\"default\":\"neural\",\"wallpapers\":[";
        for (const QByteArray id : {"neural", "neural-plain", "dune", "dune-plain", "fjord", "fjord-plain"}) {
            QDir().mkpath(path() + QLatin1Char('/') + QString::fromLatin1(id));
            for (const char *v : {"dark", "light"}) {
                QFile f(path() + QLatin1Char('/') + QString::fromLatin1(id) + QLatin1Char('/') + QString::fromLatin1(v) + QStringLiteral("-3840x2160.jpg"));
                if (!f.open(QIODevice::WriteOnly)) qFatal("cannot write a test wallpaper");
                // one pixel: a picture by its content, whatever the name says
                f.write(QByteArray::fromBase64("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="));
            }
            index += "{\"id\":\"" + id + "\",\"title\":\"" + id + "\",";
            if (id.endsWith("-plain")) index += "\"plainOf\":\"" + id.chopped(6) + "\",";
            index += "\"variants\":[\"dark\",\"light\"],\"files\":{\"dark\":{\"3840x2160\":\"" + id + "/dark-3840x2160.jpg\"},"
                     "\"light\":{\"3840x2160\":\"" + id + "/light-3840x2160.jpg\"}}},";
        }
        index.chop(1);
        QFile f(path() + QStringLiteral("/index.json"));
        if (!f.open(QIODevice::WriteOnly)) qFatal("cannot write the test index");
        f.write(index + "]}");
    }
};
