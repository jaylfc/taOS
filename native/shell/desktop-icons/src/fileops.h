// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>
#include <QStringList>

struct DesktopItem;

// What the desktop does to files. Every function refuses rather than overwrite, and says why in plain words.
namespace FileOps {
// A name a file can take: not empty, no '/', not "." or "..", at most 255 bytes.
bool validName(const QString &name, QString *error);
// Renames inside the same folder. Refuses an existing name (a case-only change of the same file is allowed).
bool rename(const QString &path, const QString &newName, QString *newPath, QString *error);
// The freedesktop trash (restorable from the Files app), never unlink.
bool trash(const QString &path, QString *error);
// Empties the trash folder (files/ and info/). Returns false and says which entry failed when one cannot go.
bool emptyTrash(QString *error);
// "New folder", then "New folder 2", ... (or `base`, numbered the same way). `created` gets the path.
bool newFolder(const QString &dir, const QString &base, QString *created, QString *error);
// Moves each path into `dir`, refusing a name that already exists there and moving a folder into itself.
bool moveInto(const QStringList &paths, const QString &dir, QString *error);
// Copies each path (folders recursively) into `dir`; an existing name gets " copy", " copy 2", ...
bool copyInto(const QStringList &paths, const QString &dir, QString *error);
// Opens an item with its default app (a launcher runs), through the shell's clean app launch.
bool open(const DesktopItem &item, QString *error);
// Opens paths with one application, by its desktop file id or path.
bool openWith(const QString &desktopFile, const QStringList &paths, QString *error);
// Starts a taOS app with arguments (Change wallpaper, Display settings).
bool runApp(const QString &program, const QStringList &args, QString *error);
}
