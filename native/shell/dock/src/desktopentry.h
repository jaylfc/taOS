// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QString>
#include <QStringList>
#include <QVector>

struct DesktopAction {
    QString id, name, exec;
};

// A freedesktop .desktop file (Desktop Entry spec), the part the dock needs.
struct DesktopEntry {
    QString id;               // file id without ".desktop" (subdirectories joined with "-")
    QString path;
    QString name, icon, exec, startupWMClass, taosAppId;
    QString containerApp;     // X-taOS-ContainerApp: an app installed in an app group (its launcher, not a host copy of the same program)
    QString location;         // X-taOS-Location: "host", "app-group:<name>", "container:<id>", "vm:<name>", "device:<id>", "web:<origin>"
    bool noDisplay = false, hidden = false, terminal = false, singleMainWindow = false;
    QVector<DesktopAction> actions;
    // The action that opens a new window (new-window / NewWindow / a name "New Window"), or null.
    const DesktopAction *newWindowAction() const;
    bool valid() const { return !id.isEmpty() && !exec.isEmpty() && !name.isEmpty(); }
    // First word of Exec, as a base name ("env FOO=1 foot" gives "foot" after the env prefix).
    QString execBase() const;
    // Location helpers
    bool isHost() const { return location == QLatin1String("host"); }
    bool isAppGroup() const { return location.startsWith(QLatin1String("app-group:")); }
    bool isContainer() const { return location.startsWith(QLatin1String("container:")); }
    bool isVM() const { return location.startsWith(QLatin1String("vm:")); }
    bool isDevice() const { return location.startsWith(QLatin1String("device:")); }
    bool isWeb() const { return location.startsWith(QLatin1String("web:")); }
    QString locationLabel() const;  // human-readable: "This computer", "App Group: Chromium", etc.
    // Unique key for dock grouping: (desktopId, location)
    QString dockKey() const { return location.isEmpty() ? id : id + QLatin1Char('|') + location; }
};

namespace Desktop {
bool parse(const QByteArray &data, const QString &id, DesktopEntry *out);
// Exec line to program and arguments: field codes removed, quotes honoured.
bool commandLine(const QString &exec, QString *program, QStringList *args);
QStringList defaultDirs();   // $XDG_DATA_HOME/applications, then every $XDG_DATA_DIRS/applications
}

// Every launchable application, indexed for the dock.
class DesktopIndex {
public:
    // Earlier directories win (the person's own entries override the system's).
    void scan(const QStringList &dirs);
    void add(const DesktopEntry &e);     // tests and fixtures
    const DesktopEntry *byId(const QString &id) const;
    // The entry a window with this app_id belongs to: id, case-insensitive id, StartupWMClass,
    // the last segment of a reverse-DNS id, then Exec's program name. Null when none.
    const DesktopEntry *matchWindow(const QString &appId) const;
    // Match a window with app_id and sandbox identity (location from pid namespace / socket).
    const DesktopEntry *matchWindowWithSandbox(const QString &appId, const QString &sandboxLocation) const;
    const QVector<DesktopEntry> &all() const { return m_entries; }
private:
    QVector<DesktopEntry> m_entries;
    QHash<QString, int> m_byId;
};
