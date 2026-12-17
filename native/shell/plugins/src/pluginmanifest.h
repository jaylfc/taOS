// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonObject>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

// A taOS plugin's manifest.json (schemaVersion 1). See native/shell/plugins/README.md for every field.
//
// The host supports taos_api 1.0. A plugin built for a later minor (1.1) or another major needs things
// this host does not have: it is kept installed, switched off, and the person is told in plain words.
namespace PluginApi {
constexpr int kMajor = 1;
constexpr int kMinor = 0;
// The extension points this host draws. Others in a manifest are reported and ignored.
inline QStringList points() { return {QStringLiteral("audio.device"), QStringLiteral("settings.panel")}; }
// What a plugin may ask for. Asked, shown at install, not yet enforced by a sandbox.
inline QStringList grants() {
    return {QStringLiteral("bluetooth.device"), QStringLiteral("media.control"), QStringLiteral("audio.state"),
            QStringLiteral("notifications")};
}
// The engine contract: every engine offers this interface at this path, on a bus name derived from its id.
inline QString enginePath() { return QStringLiteral("/org/taos/Plugin"); }
inline QString engineInterface() { return QStringLiteral("org.taos.Plugin1"); }
QString engineBusName(const QString &pluginId);  // org.taos.plugin.<id>
// Reverse-DNS ids only: letters, digits, dots and dashes, at least one dot, no "..", no slash.
bool validId(const QString &id);
// Where the packages that come with taOS live ($TAOS_PLUGIN_PACKAGES, colon separated, else share/taos/
// plugin-packages next to the program, in /usr/local and in /usr).
QStringList systemPackageDirs();
// A package that comes with taOS: it sits in one of those folders. Until plugin signing, sandboxed
// grants and a filtered bus exist, only these may be installed (by the Store or by taos-plugins).
bool isFirstParty(const QString &packageDir);
}  // namespace PluginApi

// Is this BlueZ device the plugin's kind of device: any of the listed service UUIDs, or a modalias
// prefix ("bluetooth:v004Cp2014"). The face and the engine evaluate the same matcher.
struct DeviceMatcher {
    QStringList uuids, modalias;
    bool isEmpty() const { return uuids.isEmpty() && modalias.isEmpty(); }
    bool matches(const QStringList &deviceUuids, const QString &deviceModalias) const;
    static DeviceMatcher fromJson(const QJsonObject &o);
};

struct PluginManifest {
    QString id, name, version, author, description, license, taosApi, signature;
    QString icon;                        // optional: an .svg or .png in the plugin folder
    int apiMajor = -1, apiMinor = -1;
    QStringList extends;                 // the points it uses (known ones only)
    QStringList unknownPoints;           // in the manifest, not drawn by this host
    QString engineExec;                  // relative to the plugin folder; empty: no engine
    QStringList engineArgs;
    QVariantMap actions;                 // name -> argument type: "" none, "s" text, "b" on/off, "i" number
    QVariantList grants;                 // [{id, why}]
    DeviceMatcher match;                 // audio.device
    QVariantList deviceSection;          // audio.device widgets
    QString deviceGlyph;                 // audio.device: earbuds, headphones or speaker for the device row
    QString deviceSummary, deviceSummaryIf;  // audio.device: a short "{key}" line added to the row's subtitle
    QString settingsTitle, settingsPage, settingsVisibleIf;
    QVariantList settingsSection;        // settings.panel widgets
    QStringList errors;                  // empty: valid

    bool valid() const { return errors.isEmpty(); }
    bool apiSupported() const { return apiMajor == PluginApi::kMajor && apiMinor >= 0 && apiMinor <= PluginApi::kMinor; }
    bool hasPoint(const QString &p) const { return extends.contains(p); }

    // Reads and checks a manifest. `dir`, when given, is the plugin folder: the engine file must be in it,
    // a regular file (not a link) and executable.
    static PluginManifest parse(const QByteArray &json, const QString &dir = QString());
    static PluginManifest load(const QString &dir);
};
