// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QMetaEnum>
#include <QString>

namespace taos {

// Where an app runs: the one location model the native shell shares. The launcher and the dock parse the
// same X-taOS desktop keys into the same normalised kind + human label, so a host copy and an app-group
// copy of the same program are unmistakable in both. This header is pure (Qt::Core only) and lives in the
// applaunch library so both the launcher's search core and the dock's core link the very code they run.
enum class LocationKind { Host, Group, Container, VM, Remote, Web };

struct LocationInfo {
    LocationKind kind = LocationKind::Host;
    QString label;            // empty for a host app or an unnamed remote; otherwise the group name, the container/VM label, "on <machine>", or "Web"
    bool unsandboxed = true;  // true only for a host app: it runs directly on this computer
    bool operator==(const LocationInfo &o) const { return kind == o.kind && label == o.label && unsandboxed == o.unsandboxed; }
};

// The stable wire name of a kind (what X-taOS-Location, the dock key and the QML pill use).
inline const char *locationKindName(LocationKind k) {
    switch (k) {
    case LocationKind::Host: return "host";
    case LocationKind::Group: return "group";
    case LocationKind::Container: return "container";
    case LocationKind::VM: return "vm";
    case LocationKind::Remote: return "remote";
    case LocationKind::Web: return "web";
    }
    return "host";
}

// Split an X-taOS-Location value ("host", "app-group:<name>", "container:<id>", "vm:<name>",
// "remote:<machine>", "web:<origin>") into its kind and the label after the colon.
inline LocationInfo locationFromRaw(const QString &raw) {
    LocationInfo info;
    const int colon = raw.indexOf(QLatin1Char(':'));
    const QString kind = colon < 0 ? raw : raw.left(colon);
    const QString value = colon < 0 ? QString() : raw.mid(colon + 1);
    if (kind == QLatin1String("host")) {
        info.kind = LocationKind::Host;
        info.label = QString();
        info.unsandboxed = true;
    } else if (kind == QLatin1String("app-group")) {
        info.kind = LocationKind::Group;
        info.label = value;
        info.unsandboxed = false;
    } else if (kind == QLatin1String("container")) {
        info.kind = LocationKind::Container;
        info.label = value;
        info.unsandboxed = false;
    } else if (kind == QLatin1String("vm")) {
        info.kind = LocationKind::VM;
        info.label = value;
        info.unsandboxed = false;
    } else if (kind == QLatin1String("remote")) {
        info.kind = LocationKind::Remote;
        info.label = value.isEmpty() ? QString() : QStringLiteral("on ") + value;
        info.unsandboxed = false;
    } else if (kind == QLatin1String("web")) {
        info.kind = LocationKind::Web;
        info.label = QStringLiteral("Web");
        info.unsandboxed = false;
    } else {
        info.kind = LocationKind::Host;   // an unknown value is treated as the host
        info.label = QString();
        info.unsandboxed = true;
    }
    return info;
}

// Normalise an app's location. An explicit X-taOS-Location wins; otherwise the location is derived from
// the other X-taOS keys (an app group, a container app, or a web app), and an entry with none of them is
// a host app. `location`, `appGroup`, `containerApp` and `webApp` are the four parsed fields.
inline LocationInfo locationFrom(const QString &location, const QString &appGroup, const QString &containerApp, const QString &webApp) {
    if (!location.isEmpty()) return locationFromRaw(location);
    if (!appGroup.isEmpty()) {
        LocationInfo i;
        i.kind = LocationKind::Group;
        i.label = appGroup;
        i.unsandboxed = false;
        return i;
    }
    if (!containerApp.isEmpty()) {
        LocationInfo i;
        i.kind = LocationKind::Container;
        i.label = containerApp;
        i.unsandboxed = false;
        return i;
    }
    if (!webApp.isEmpty()) {
        LocationInfo i;
        i.kind = LocationKind::Web;
        i.label = QStringLiteral("Web");
        i.unsandboxed = false;
        return i;
    }
    LocationInfo i;
    i.kind = LocationKind::Host;
    i.label = QString();
    i.unsandboxed = true;
    return i;
}

// The same four fields as one raw X-taOS-Location value, for code that carries the location as a string
// (the dock's items, the corner-mark letter, window-to-entry matching). Same precedence as locationFrom, so
// locationFromRaw(locationRawFrom(...)) == locationFrom(...): an explicit X-taOS-Location wins, then
// "app-group:<g>", "container:<c>", "web:<id>", and "host" for an entry with none of them.
inline QString locationRawFrom(const QString &location, const QString &appGroup, const QString &containerApp, const QString &webApp) {
    if (!location.isEmpty()) return location;
    if (!appGroup.isEmpty()) return QStringLiteral("app-group:") + appGroup;
    if (!containerApp.isEmpty()) return QStringLiteral("container:") + containerApp;
    if (!webApp.isEmpty()) return QStringLiteral("web:") + webApp;
    return QStringLiteral("host");
}

}  // namespace taos