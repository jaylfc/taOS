// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A stand-in for taos-desktop-update and pkexec: it prints what a JSON file says and records what it was asked.
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include "rig.h"

namespace FakeUpdate {

inline void write(const QString &path, const QByteArray &data, bool exec = false)
{
    QFile f(path + u".new");
    f.open(QIODevice::WriteOnly);
    f.write(data);
    if (exec) f.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
    f.close();
    QFile::remove(path);
    f.rename(path);
}

inline void status(const Rig &rig, const QJsonObject &o) { write(rig.path("status.json"), QJsonDocument(o).toJson()); }
inline void check(const Rig &rig, const QJsonObject &o) { write(rig.path("check.json"), QJsonDocument(o).toJson()); }

inline void install(const Rig &rig)
{
    const QByteArray dir = rig.path("").toUtf8();
    write(rig.path("taos-desktop-update"), "#!/bin/sh\nexec cat '" + dir + "'$1.json\n", true);
    write(rig.path("elevate"), "#!/bin/sh\nshift\necho \"$@\" >>'" + dir + "asked'\n"
                               "exit $(cat '" + dir + "code' 2>/dev/null || echo 0)\n", true);
}

inline QJsonObject progress(const char *phase, const char *step = "", int percent = 0, const char *message = "")
{
    return {{"phase", phase}, {"step", step}, {"percent", percent}, {"message", message},
            {"time", QDateTime::currentMSecsSinceEpoch() / 1000.0}};
}

inline QJsonObject installed(const char *version, bool canGoBack, const QJsonArray &history = {})
{
    return {{"installed", version ? QJsonValue(version) : QJsonValue()}, {"can_go_back", canGoBack},
            {"previous", canGoBack ? "installed by hand" : QJsonValue()}, {"history", history},
            {"progress", progress("idle")}};
}

inline QJsonObject offer()
{
    return {{"state", "available"}, {"message", ""},
            {"offer", QJsonObject{{"commit", QString(40, u'a')}, {"size", 71800000},
                                  {"changes", QJsonArray{
                QJsonObject{{"title", "Software update"}, {"text", "Update this desktop from Settings, and go back if something is wrong."}},
                QJsonObject{{"title", "Overview desktop"}, {"text", "Widgets and your apps on one screen."}}}}}}};
}

} // namespace FakeUpdate
