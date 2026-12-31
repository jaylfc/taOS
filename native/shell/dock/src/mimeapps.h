// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>
#include <QStringList>
#include <QVector>

// The applications that open a mime type (freedesktop mime-apps spec, the parts Open with needs):
// mimeapps.list [Default Applications] and [Added Associations] first, then every mimeinfo.cache,
// minus [Removed Associations]. Entries that no longer exist or are hidden are dropped.
struct MimeApp {
    QString id;     // desktop file id ("thunar.desktop")
    QString name;
    QString icon;
    bool isDefault = false;
};

namespace MimeApps {
// `dataDirs`/`configDirs` empty: the XDG defaults ($XDG_DATA_HOME + $XDG_DATA_DIRS, $XDG_CONFIG_HOME + $XDG_CONFIG_DIRS).
QVector<MimeApp> forType(const QString &mime, const QStringList &dataDirs = {}, const QStringList &configDirs = {});
// Only the apps listed for exactly this type (forType falls back to the type's parents).
QVector<MimeApp> forExactType(const QString &mime, const QStringList &dataDirs = {}, const QStringList &configDirs = {});
// Every file that may name a default, the first one wins: the person's own folder, the system's, then the
// application folders; in each the desktop's own "<desktop>-mimeapps.list" before the common mimeapps.list.
QStringList lists();
QStringList desktopNames();   // $XDG_CURRENT_DESKTOP, lower case
// The desktop file id of the file manager that opens folders: the first app of forExactType("inode/directory")
// whose desktop entry has the category FileManager (the person's default when it is one). Empty when there is none.
QString fileManager(const QStringList &dataDirs = {}, const QStringList &configDirs = {});
}
