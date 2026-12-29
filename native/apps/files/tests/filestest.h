// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the Files engine tests share: a private home on disk and the stand-in controller.
#include <QDir>
#include <QFile>
#include <QTemporaryDir>

#include "apphost.h"

using namespace Qt::StringLiterals;

/// A home of its own, with its own trash and XDG folders, on the same disk as the files in it.
/// Set before QCoreApplication looks anything up.
struct TestHome {
    QTemporaryDir dir{QDir::currentPath() + u"/home-XXXXXX"_s};
    TestHome()
    {
        qputenv("HOME", dir.path().toUtf8());
        qputenv("XDG_DATA_HOME", (dir.path() + u"/.local/share"_s).toUtf8());
        qputenv("XDG_CONFIG_HOME", (dir.path() + u"/.config"_s).toUtf8());
    }
    QString path(const QString &rel = {}) const { return rel.isEmpty() ? dir.path() : dir.path() + u'/' + rel; }
};

inline void writeFile(const QString &path, const QByteArray &data = "abc")
{
    QDir().mkpath(QFileInfo(path).path());
    QFile f(path);
    if (f.open(QIODevice::WriteOnly | QIODevice::Truncate))
        f.write(data);
}
inline QByteArray readFile(const QString &path)
{
    QFile f(path);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray("<cannot read>");
}
inline QStringList namesOf(QObject *engine) { return engine->property("names").toStringList(); }
inline QString prop(QObject *engine, const char *name) { return engine->property(name).toString(); }

/// The stand-in controller and one signed-in client.
struct Stage {
    FakeHost fake;
    AppHost host{fake.url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.files"_s};
    Taos::Client *client() { return host.session().client(); }
    void knob(const QJsonObject &o) { fake.post("/__fake/files", o); }
    void seed() { knob({{u"seed"_s, true}}); }
    QJsonArray requests() { return QJsonDocument::fromJson(fake.get("/__fake/files")).object().value(u"reqs"_s).toArray(); }
    /// "METHOD /path" of every request since the last seed.
    QStringList asked()
    {
        QStringList out;
        for (const QJsonValue &v : requests())
            out << v.toObject().value(u"method"_s).toString() + u' ' + v.toObject().value(u"path"_s).toString();
        return out;
    }
};

#define FILES_TEST_MAIN(T)                                                                                   \
    int main(int argc, char **argv)                                                                          \
    {                                                                                                        \
        TestHome home;                                                                                       \
        qputenv("TEST_HOME", home.path().toUtf8());                                                          \
        QGuiApplication app(argc, argv);                                                                     \
        T test;                                                                                              \
        return QTest::qExec(&test, argc, argv);                                                              \
    }
