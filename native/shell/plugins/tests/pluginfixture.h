// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A demo plugin for the host's tests: every declarative widget type, an audio.device matcher on a made-up
// service UUID, a settings.panel, and the fake engine (fakeengine.cpp) as its engine. Nothing AirPods.
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

namespace Fixture {
inline QString demoUuid() { return QStringLiteral("0000feed-0000-1000-8000-00805f9b34fb"); }

inline QJsonObject demoManifest(const QString &id = QStringLiteral("org.example.demo")) {
    const QJsonArray section{
        QJsonObject{{"type", "status"}, {"text", "{model}, ready"}, {"visibleIf", "ready"}},
        QJsonObject{{"type", "battery"}, {"cells", QJsonArray{QJsonObject{{"label", "Left"}, {"level", "left"}, {"charging", "leftCharging"}},
                                                             QJsonObject{{"label", "Right"}, {"level", "right"}, {"charging", "rightCharging"}},
                                                             QJsonObject{{"label", "Case"}, {"level", "case"}}}}},
        QJsonObject{{"type", "segmented"}, {"label", "Mode"}, {"options", "modes"}, {"current", "mode"},
                    // the same four labels as AirPods noise control: they must all fit the menu without an ellipsis
                    {"labels", QJsonObject{{"off", QJsonObject{{"label", "Off"}}}, {"on", QJsonObject{{"label", "Noise"}, {"name", "Noise cancellation"}}},
                                           {"listen", QJsonObject{{"label", "Transparency"}}}, {"adaptive", QJsonObject{{"label", "Adaptive"}}}}},
                    {"action", "setMode"}},
        QJsonObject{{"type", "toggle"}, {"title", "Lights"}, {"note", "Little lights on the buds"}, {"bind", "on"}, {"action", "setOn"}},
        QJsonObject{{"type", "rename"}, {"label", "Name"}, {"bind", "name"}, {"action", "rename"}},
        QJsonObject{{"type", "button"}, {"label", "Try again"}, {"action", "retry"}, {"visibleIf", "!ready"}},
        QJsonObject{{"type", "button"}, {"label", "Find"}, {"action", "find"}}};
    return QJsonObject{
        {"schemaVersion", 1}, {"id", id}, {"name", "Demo Buds"}, {"version", "1.0.0"}, {"author", "taOS tests"},
        {"description", "A plugin for the host's tests"}, {"license", "AGPL-3.0-or-later"}, {"taos_api", "1.0"},
        {"extends", QJsonArray{"audio.device", "settings.panel"}},
        {"engine", QJsonObject{{"exec", "bin/engine"}, {"args", QJsonArray{}}}},
        {"actions", QJsonObject{{"setMode", "s"}, {"setOn", "b"}, {"rename", "s"}, {"retry", ""}, {"find", ""}}},
        {"grants", QJsonArray{QJsonObject{{"id", "bluetooth.device"}, {"why", "talk to the buds"}}}},
        {"signature", "local"},
        {"audio.device", QJsonObject{{"match", QJsonObject{{"uuids", QJsonArray{demoUuid()}}}}, {"glyph", "earbuds"},
                                     {"summary", "L {left}%  R {right}%"}, {"summaryIf", "ready"}, {"section", section}}},
        {"settings.panel", QJsonObject{{"title", "Demo Buds"}, {"page", "network"}, {"visibleIf", "present"}, {"section", section}}}};
}

// Writes a package folder: manifest.json and bin/engine (the fake engine). Returns the folder.
inline QString writePackage(const QString &parent, const QJsonObject &manifest, const QString &folder = QString()) {
    const QString dir = parent + QLatin1Char('/') + (folder.isEmpty() ? manifest.value(QStringLiteral("id")).toString() : folder);
    QDir().mkpath(dir + QStringLiteral("/bin"));
    QFile m(dir + QStringLiteral("/manifest.json"));
    m.open(QIODevice::WriteOnly | QIODevice::Truncate);
    m.write(QJsonDocument(manifest).toJson());
    m.close();
    QFile::remove(dir + QStringLiteral("/bin/engine"));
    QFile::copy(QStringLiteral(TAOS_FAKE_ENGINE), dir + QStringLiteral("/bin/engine"));
    QFile::setPermissions(dir + QStringLiteral("/bin/engine"), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
    return dir;
}
}  // namespace Fixture
