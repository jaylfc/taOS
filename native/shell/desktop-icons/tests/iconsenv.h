// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDir>
#include <QFile>
#include <QProcessEnvironment>
#include <QTemporaryDir>

// An isolated home for one test: the desktop folder, the trash, the settings and the runtime folder all live in a
// temporary directory, so nothing here can touch a real ~/Desktop, the real trash or a running desktop.
struct IconsHome {
    QTemporaryDir dir;
    QString desktop() const { return dir.path() + "/Desktop"; }
    QString data() const { return dir.path() + "/data"; }
    QString trashFiles() const { return data() + "/Trash/files"; }
    QString trashInfo() const { return data() + "/Trash/info"; }
    QString settings() const { return dir.path() + "/config/taos/desktop-icons.json"; }
    QString runtime() const { return dir.path() + "/run"; }
    IconsHome() {
        QDir().mkpath(desktop());
        QDir().mkpath(runtime());
        QFile::setPermissions(runtime(), QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        qputenv("HOME", dir.path().toUtf8());
        qputenv("TAOS_DESKTOP_DIR", desktop().toUtf8());
        qputenv("XDG_DATA_HOME", data().toUtf8());
        qputenv("XDG_CONFIG_HOME", (dir.path() + "/config").toUtf8());
        // the system data dirs stay reachable for the mime database (descriptions), after a private one
        qputenv("XDG_DATA_DIRS", (dir.path() + "/sysdata:/usr/local/share:/usr/share").toUtf8());
        qputenv("XDG_CONFIG_DIRS", (dir.path() + "/sysconfig").toUtf8());
        qputenv("XDG_RUNTIME_DIR", runtime().toUtf8());
        qputenv("TAOS_DESKTOP_ICONS_CONFIG", settings().toUtf8());
    }
    QString write(const QString &name, const QByteArray &body = "x") const {
        QFile f(desktop() + u'/' + name);
        f.open(QIODevice::WriteOnly);
        f.write(body);
        return f.fileName();
    }
    QString mkdir(const QString &name) const {
        QDir().mkpath(desktop() + u'/' + name);
        return desktop() + u'/' + name;
    }
};
