// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>
#include <QVector>

struct IconSettings;

// One thing on the desktop. `key` is stable across renames of other items and across restarts:
// "home", "trash", or "file:<file name>" for the desktop folder's entries.
struct DesktopItem {
    QString key;
    QString kind;          // home | trash | folder | file | launcher
    QString name;          // the label (a launcher's Name, else the file name)
    QString fileName;      // the entry's file name in the desktop folder ("" for home and trash)
    QString path;          // absolute path (the trash's files folder for trash)
    QString iconName;      // an icon theme name or an absolute icon path
    QString thumbnail;     // absolute path of an image to show instead of the icon ("" for none)
    QString description;   // the kind in words: "Folder", "PDF document", "Launcher for Files"
    QString mime;
    qint64 mtime = 0;      // ms since the epoch
    qint64 size = 0;       // bytes (files), or the number of entries (folders, trash)
};

namespace DesktopItems {
QString desktopDir();      // $TAOS_DESKTOP_DIR, else the XDG desktop folder (~/Desktop)
QString trashDir();        // $XDG_DATA_HOME/Trash (files/ and info/ inside)
int trashCount();          // entries in the trash; -1 when it cannot be read
// Home and Trash (as the settings allow), then the desktop folder's entries in the settings' order.
QVector<DesktopItem> scan(const IconSettings &s);
void sort(QVector<DesktopItem> *items, const QString &by);   // name | kind | date | none (name)
// An item by key, file name, label or absolute path (case-sensitive first, then case-insensitive). -1 when none.
int find(const QVector<DesktopItem> &items, const QString &query);
}
