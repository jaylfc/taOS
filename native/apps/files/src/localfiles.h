// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The files of this computer, read and changed directly, as the person. Nothing here asks the controller.
// Every change refuses rather than writes over something, and says why in plain words. A link is a thing of
// its own: it is listed as a link, and renaming, copying or binning it never touches what it points at.
#include <QJsonArray>
#include <QString>

namespace Taos::FilesApp {

struct Listing {
    enum Status { Ok, Denied, Gone, Failed };
    Status status = Ok;
    QJsonArray rows; ///< {name, is_dir, size, modified, is_link}; size -1 and modified 0: not known
};

/// Reads one folder. Safe to call on any thread.
Listing scanFolder(const QString &dir);

/// "" when `name` can name a file, else one sentence: one path segment, not "." or "..", at most 255 bytes.
QString nameProblem(const QString &name);
bool newFolder(const QString &dir, const QString &name, QString *error);
/// Within `dir`.
bool renameEntry(const QString &dir, const QString &name, const QString &newName, QString *error);
/// Copies `from` (a file, a folder with all in it, or a link) to `toDir`/`name`. Nothing appears under the
/// name until the copy is whole. Safe to call on any thread.
bool copyEntry(const QString &from, const QString &toDir, const QString &name, QString *error);
/// The freedesktop trash, never unlink.
bool moveToBin(const QString &path, QString *error);

} // namespace Taos::FilesApp
