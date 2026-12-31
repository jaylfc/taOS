// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QString>
#include <QStringList>
#include <QVector>
#include <functional>

struct DesktopAction {
    QString id, name, exec;
};

// A freedesktop .desktop file (Desktop Entry spec), the part the dock needs.
struct DesktopEntry {
    QString id;               // file id without ".desktop" (subdirectories joined with "-")
    QString path;
    QString name, icon, exec, startupWMClass, taosAppId;
    QStringList categories;     // Categories, split on ';'
    QStringList mimeTypes;      // MimeType, split on ';': the types this app says it opens
    QString containerApp;     // X-taOS-ContainerApp: an app installed in an app group (its launcher, not a host copy of the same program)
    QString appGroup;         // X-taOS-AppGroup: the app group this entry belongs to (empty for a host app)
    QString webApp;           // X-taOS-WebApp: id of a web app this entry launches
    QString location;         // X-taOS-Location: "host", "app-group:<name>", "container:<id>", "vm:<name>", "remote:<machine>", "web:<origin>"
    // Where this app runs, from all four X-taOS keys (taos::locationRawFrom, the launcher's rule): the explicit
    // X-taOS-Location, else the app group, container app or web app, else "host". Never empty.
    QString effectiveLocation() const;
    bool noDisplay = false, hidden = false, terminal = false, singleMainWindow = false;
    QVector<DesktopAction> actions;
    // The action that opens a new window (new-window / NewWindow / a name "New Window"), or null.
    const DesktopAction *newWindowAction() const;
    bool valid() const { return !id.isEmpty() && !exec.isEmpty() && !name.isEmpty(); }
    // First word of Exec, as a base name ("env FOO=1 foot" gives "foot" after the env prefix).
    QString execBase() const;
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
    // The entry of the window that runs in `location` (what the window engine reports, "" when unknown). With a
    // known place only a launcher of that place matches (a "host" window also takes a web app's, which is a
    // browser window of this computer), so the same program on the computer and in an app group never folds into
    // one; null when that place has none. With an unknown place this is matchWindow.
    const DesktopEntry *matchWindowWithSandbox(const QString &appId, const QString &location) const;
    const QVector<DesktopEntry> &all() const { return m_entries; }
private:
    // matchWindow's rules, over the entries `here` accepts.
    const DesktopEntry *match(const QString &appId, const std::function<bool(const DesktopEntry &)> &here) const;
    QVector<DesktopEntry> m_entries;
    QHash<QString, int> m_byId;
};
