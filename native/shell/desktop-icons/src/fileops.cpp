// SPDX-License-Identifier: AGPL-3.0-or-later
#include "fileops.h"

#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>
#include <QStandardPaths>

#include "applaunch.h"
#include "desktopitems.h"
#include "mimeapps.h"

namespace {
QString uniqueIn(const QString &dir, const QString &base, const QString &suffix) {
    const QDir d(dir);
    for (int n = 1; n < 10000; ++n) {
        const QString name = (n == 1 ? base : QStringLiteral("%1 %2").arg(base).arg(n)) + suffix;
        if (!QFileInfo::exists(d.filePath(name)) && !QFileInfo(d.filePath(name)).isSymLink()) return name;
    }
    return QString();
}

bool copyTree(const QString &from, const QString &to, QString *error) {
    const QFileInfo fi(from);
    if (fi.isSymLink()) {
        if (QFile::link(fi.symLinkTarget(), to)) return true;
        if (error) *error = QObject::tr("Could not copy the link %1").arg(fi.fileName());
        return false;
    }
    if (!fi.isDir()) {
        if (QFile::copy(from, to)) return true;
        if (error) *error = QObject::tr("Could not copy %1").arg(fi.fileName());
        return false;
    }
    if (!QDir().mkdir(to)) { if (error) *error = QObject::tr("Could not create %1").arg(QFileInfo(to).fileName()); return false; }
    const QDir src(from);
    for (const QString &n : src.entryList(QDir::AllEntries | QDir::NoDotAndDotDot | QDir::Hidden | QDir::System))
        if (!copyTree(src.filePath(n), QDir(to).filePath(n), error)) return false;
    return true;
}

QString gio() { return QStandardPaths::findExecutable(QStringLiteral("gio")); }
}  // namespace

bool FileOps::validName(const QString &name, QString *error) {
    const QString n = name.trimmed();
    if (n.isEmpty()) { if (error) *error = QObject::tr("A name cannot be empty."); return false; }
    if (n.contains(u'/')) { if (error) *error = QObject::tr("A name cannot contain \"/\"."); return false; }
    if (n == u"." || n == u"..") { if (error) *error = QObject::tr("\"%1\" is not a name a file can have.").arg(n); return false; }
    if (n.toUtf8().size() > 255) { if (error) *error = QObject::tr("That name is too long."); return false; }
    return true;
}

bool FileOps::rename(const QString &path, const QString &newName, QString *newPath, QString *error) {
    if (!validName(newName, error)) return false;
    const QFileInfo fi(path);
    if (!fi.exists() && !fi.isSymLink()) { if (error) *error = QObject::tr("\"%1\" is no longer there.").arg(fi.fileName()); return false; }
    const QString name = newName.trimmed();
    const QString target = fi.dir().filePath(name);
    if (name == fi.fileName()) { if (newPath) *newPath = path; return true; }
    const bool caseOnly = name.compare(fi.fileName(), Qt::CaseInsensitive) == 0;
    if (!caseOnly && (QFileInfo::exists(target) || QFileInfo(target).isSymLink())) {
        if (error) *error = QObject::tr("A file named \"%1\" already exists here.").arg(name);
        return false;
    }
    if (!QFile::rename(path, target)) { if (error) *error = QObject::tr("\"%1\" could not be renamed.").arg(fi.fileName()); return false; }
    if (newPath) *newPath = target;
    return true;
}

bool FileOps::trash(const QString &path, QString *error) {
    QFile f(path);
    if (!f.exists() && !QFileInfo(path).isSymLink()) { if (error) *error = QObject::tr("\"%1\" is no longer there.").arg(QFileInfo(path).fileName()); return false; }
    // Qt does not create the home trash: a fresh account (no ~/.local/share yet) would refuse every trash.
    const QString t = DesktopItems::trashDir();
    if (!QFileInfo(t + QStringLiteral("/files")).isDir() || !QFileInfo(t + QStringLiteral("/info")).isDir()) {
        QDir().mkpath(t + QStringLiteral("/files"));
        QDir().mkpath(t + QStringLiteral("/info"));
        QFile::setPermissions(t, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
    }
    if (!f.moveToTrash()) {
        if (error) *error = QObject::tr("\"%1\" could not be moved to the Trash.").arg(QFileInfo(path).fileName());
        return false;
    }
    return true;
}

bool FileOps::emptyTrash(QString *error) {
    const QString base = DesktopItems::trashDir();
    for (const QString sub : {QStringLiteral("/files"), QStringLiteral("/info")}) {
        QDir d(base + sub);
        if (!d.exists()) continue;
        for (const QFileInfo &fi : d.entryInfoList(QDir::AllEntries | QDir::NoDotAndDotDot | QDir::Hidden | QDir::System)) {
            const bool ok = fi.isDir() && !fi.isSymLink() ? QDir(fi.absoluteFilePath()).removeRecursively() : QFile::remove(fi.absoluteFilePath());
            if (!ok) { if (error) *error = QObject::tr("\"%1\" in the Trash could not be removed.").arg(fi.fileName()); return false; }
        }
    }
    return true;
}

bool FileOps::newFolder(const QString &dir, const QString &base, QString *created, QString *error) {
    const QString b = base.trimmed().isEmpty() ? QObject::tr("New folder") : base.trimmed();
    if (!validName(b, error)) return false;
    if (!QDir().mkpath(dir)) { if (error) *error = QObject::tr("The desktop folder could not be created."); return false; }
    const QString name = uniqueIn(dir, b, QString());
    if (name.isEmpty() || !QDir(dir).mkdir(name)) { if (error) *error = QObject::tr("The folder could not be created."); return false; }
    if (created) *created = QDir(dir).filePath(name);
    return true;
}

bool FileOps::moveInto(const QStringList &paths, const QString &dir, QString *error) {
    const QString target = QDir::cleanPath(QFileInfo(dir).absoluteFilePath());
    for (const QString &p : paths) {
        const QFileInfo fi(p);
        const QString src = QDir::cleanPath(fi.absoluteFilePath());
        if (target == src || target.startsWith(src + u'/')) { if (error) *error = QObject::tr("A folder cannot go inside itself."); return false; }
        if (fi.absolutePath() == target) continue;   // already there
        const QString to = QDir(target).filePath(fi.fileName());
        if (QFileInfo::exists(to) || QFileInfo(to).isSymLink()) {
            if (error) *error = QObject::tr("\"%1\" already has an item named \"%2\".").arg(QFileInfo(target).fileName(), fi.fileName());
            return false;
        }
        if (!QFile::rename(src, to)) { if (error) *error = QObject::tr("\"%1\" could not be moved.").arg(fi.fileName()); return false; }
    }
    return true;
}

bool FileOps::copyInto(const QStringList &paths, const QString &dir, QString *error) {
    for (const QString &p : paths) {
        const QFileInfo fi(p);
        if (!fi.exists() && !fi.isSymLink()) { if (error) *error = QObject::tr("\"%1\" is no longer there.").arg(fi.fileName()); return false; }
        QString name = fi.fileName();
        if (QFileInfo::exists(QDir(dir).filePath(name))) {
            const QString suffix = fi.isDir() || fi.completeSuffix().isEmpty() ? QString() : u'.' + fi.completeSuffix();
            const QString stem = suffix.isEmpty() ? name : name.left(name.size() - suffix.size());
            name = uniqueIn(dir, stem + QObject::tr(" copy"), suffix);
        }
        if (name.isEmpty() || !copyTree(fi.absoluteFilePath(), QDir(dir).filePath(name), error)) return false;
    }
    return true;
}

bool FileOps::open(const DesktopItem &item, QString *error) {
    const QString g = gio();
    if (item.kind == u"launcher") {
        if (g.isEmpty()) { if (error) *error = QObject::tr("Launchers need the gio tool, which is not installed."); return false; }
        return taos::launchApp(g, {QStringLiteral("launch"), item.path}, error);
    }
    const QString target = item.kind == u"trash" ? QStringLiteral("trash:///") : item.path;
    // Folders, Home and the Trash open in a file manager, never in whatever else claims inode/directory (a text editor).
    if (item.kind == u"trash" || item.kind == u"home" || item.kind == u"folder") {
        const QString fm = MimeApps::fileManager();
        if (fm.isEmpty()) { if (error) *error = QObject::tr("No file manager is installed. Get one from the Store."); return false; }
        return openWith(fm, {target}, error);
    }
    if (!g.isEmpty()) return taos::launchApp(g, {QStringLiteral("open"), target}, error);
    return taos::launchApp(QStringLiteral("xdg-open"), {target}, error);
}

bool FileOps::openWith(const QString &desktopFile, const QStringList &paths, QString *error) {
    const QString g = gio();
    if (g.isEmpty()) { if (error) *error = QObject::tr("Open with needs the gio tool, which is not installed."); return false; }
    QString file = desktopFile;
    if (!file.startsWith(u'/')) file = QStandardPaths::locate(QStandardPaths::ApplicationsLocation, desktopFile);
    if (file.isEmpty()) { if (error) *error = QObject::tr("The app %1 is not installed.").arg(desktopFile); return false; }
    return taos::launchApp(g, QStringList{QStringLiteral("launch"), file} + paths, error);
}

bool FileOps::runApp(const QString &program, const QStringList &args, QString *error) {
    return taos::launchApp(program, args, error);
}
