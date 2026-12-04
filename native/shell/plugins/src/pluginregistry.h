// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QTimer>

#include "pluginmanifest.h"

// The plugins one person has installed: ~/.local/share/taos/plugins/<id>/ (never inside the OS tree, so
// OS updates leave them alone), whether each is switched on (~/.config/taos/plugins.json) and why one
// is off. Installing copies a checked package into place; removing deletes the folder and the plugin's
// data (~/.local/share/taos/plugin-data/<id>/). Every face (bar, Settings, Store, taos-plugins) reads
// the same files, so a change in one shows in all.
class PluginRegistry : public QObject {
    Q_OBJECT
public:
    struct Paths {
        QString root;       // installed plugins
        QString dataRoot;   // each plugin's own data
        QString stateFile;  // which are off, and why
        static Paths defaults();
    };
    struct Entry {
        QString id;             // always the folder's name: what find(), remove() and the faces go by
        PluginManifest manifest;
        QString dir;
        bool enabled = false;   // switched on by the person (and supported, and valid)
        bool switchedOn = true; // the person's choice, whatever else is true
        QString notice;         // plain words when it is off for a reason other than the person's choice
    };

    explicit PluginRegistry(const Paths &paths = Paths::defaults(), QObject *parent = nullptr);
    const Paths &paths() const { return m_paths; }
    void reload();
    // Follow the folder and the state file (other processes install, remove and switch).
    void watch();

    QList<Entry> entries() const { return m_entries; }
    const Entry *find(const QString &id) const;
    QString dataDir(const QString &id) const;   // created on demand by the engine supervisor

    // Each returns false and sets `error` to plain words when it cannot.
    bool install(const QString &packageDir, QString *error = nullptr);
    bool remove(const QString &id, QString *error = nullptr);
    bool setEnabled(const QString &id, bool on, QString *error = nullptr);
    // Switched off by the host (it kept crashing): kept installed, with this notice, until switched on again.
    void disableWithNotice(const QString &id, const QString &notice);

signals:
    void changed();
    void aboutToRemove(const QString &id);

private:
    QVariantMap readState() const;
    bool writeState(const QVariantMap &s, QString *error);
    QString pathFor(const QString &id) const;  // empty when the id is not safe

    Paths m_paths;
    QList<Entry> m_entries;
    QFileSystemWatcher m_watch;
    QTimer m_settle;
};
