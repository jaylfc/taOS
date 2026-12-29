// SPDX-License-Identifier: AGPL-3.0-or-later
// Rename and the trash behave as native/shell/desktop-icons/src/fileops.cpp does; that file belongs to the shell
// project and cannot be linked from here. Copy differs on purpose: a name that is there is refused.
#include "localfiles.h"

#include <QDir>
#include <QFile>
#include <QJsonObject>
#include <QStandardPaths>
#include <QUuid>

#include <cerrno>
#include <cstdio>
#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

using namespace Qt::StringLiterals;

namespace Taos::FilesApp {
namespace {

bool say(QString *error, const QString &text)
{
    if (error)
        *error = text;
    return false;
}

QByteArray raw(const QString &path) { return QFile::encodeName(path); }

bool present(const QString &path)
{
    struct stat st;
    return ::lstat(raw(path).constData(), &st) == 0;
}

/// Rename that never replaces: the kernel refuses when the new name is taken.
bool renameNoReplace(const QString &from, const QString &to)
{
    const QByteArray a = raw(from), b = raw(to);
    if (::syscall(SYS_renameat2, AT_FDCWD, a.constData(), AT_FDCWD, b.constData(), 1 /* RENAME_NOREPLACE */) == 0)
        return true;
    if (errno != EINVAL && errno != ENOSYS)
        return false;
    // a file system without that flag: look first
    if (present(to)) {
        errno = EEXIST;
        return false;
    }
    return ::rename(a.constData(), b.constData()) == 0;
}

bool copyTree(const QString &from, const QString &to, QString *error)
{
    const QString leaf = from.section(u'/', -1);
    struct stat st;
    if (::lstat(raw(from).constData(), &st) != 0)
        return say(error, QObject::tr("\"%1\" is no longer there.").arg(leaf));
    if (S_ISLNK(st.st_mode)) {
        QByteArray target(qsizetype(st.st_size) + 1, '\0');
        const ssize_t n = ::readlink(raw(from).constData(), target.data(), size_t(target.size()));
        if (n < 0 || n >= target.size() || ::symlink(target.left(n).constData(), raw(to).constData()) != 0)
            return say(error, QObject::tr("The link \"%1\" could not be copied.").arg(leaf));
        return true;
    }
    if (S_ISREG(st.st_mode))
        return QFile::copy(from, to) || say(error, QObject::tr("\"%1\" could not be copied.").arg(leaf));
    if (!S_ISDIR(st.st_mode))
        return say(error, QObject::tr("\"%1\" is not a file or a folder.").arg(leaf));
    const Listing inside = scanFolder(from);
    if (inside.status != Listing::Ok)
        return say(error, QObject::tr("The folder \"%1\" could not be read.").arg(leaf));
    if (::mkdir(raw(to).constData(), 0700) != 0)
        return say(error, QObject::tr("The folder \"%1\" could not be made.").arg(leaf));
    for (const QJsonValue &v : inside.rows) {
        const QString name = v.toObject().value(u"name"_s).toString();
        if (!copyTree(from + u'/' + name, to + u'/' + name, error))
            return false;
    }
    ::chmod(raw(to).constData(), st.st_mode & 07777);
    return true;
}

/// Takes away a half made copy of ours, folders that were copied read only included.
void discard(const QString &path)
{
    struct stat st;
    if (::lstat(raw(path).constData(), &st) != 0)
        return;
    if (S_ISDIR(st.st_mode)) {
        ::chmod(raw(path).constData(), 0700);
        for (const QJsonValue &v : scanFolder(path).rows)
            discard(path + u'/' + v.toObject().value(u"name"_s).toString());
        ::rmdir(raw(path).constData());
    } else {
        ::unlink(raw(path).constData());
    }
}

} // namespace

Listing scanFolder(const QString &dir)
{
    const auto failed = [] {
        const Listing::Status s = errno == EACCES || errno == EPERM ? Listing::Denied
                                  : errno == ENOENT || errno == ENOTDIR ? Listing::Gone
                                                                        : Listing::Failed;
        return Listing{s, {}};
    };
    DIR *d = ::opendir(raw(dir).constData());
    if (!d)
        return failed();
    Listing out;
    for (;;) {
        errno = 0;
        const dirent *e = ::readdir(d);
        if (!e) {
            if (errno != 0)
                out = failed();
            break;
        }
        if (qstrcmp(e->d_name, ".") == 0 || qstrcmp(e->d_name, "..") == 0)
            continue;
        struct stat st;
        if (::fstatat(::dirfd(d), e->d_name, &st, AT_SYMLINK_NOFOLLOW) != 0) {
            if (errno == ENOENT)
                continue; // gone between the two looks
            out = failed();
            break;
        }
        const bool link = S_ISLNK(st.st_mode);
        const bool known = !link || ::fstatat(::dirfd(d), e->d_name, &st, 0) == 0;
        const bool folder = known && S_ISDIR(st.st_mode);
        out.rows.append(QJsonObject{{u"name"_s, QFile::decodeName(e->d_name)},
                                    {u"is_dir"_s, folder},
                                    {u"size"_s, !known ? -1.0 : folder ? 0.0 : double(st.st_size)},
                                    {u"modified"_s, known ? double(st.st_mtime) : 0.0},
                                    {u"is_link"_s, link}});
    }
    ::closedir(d);
    return out;
}

QString nameProblem(const QString &name)
{
    if (name.trimmed().isEmpty())
        return QObject::tr("A name cannot be empty.");
    if (name.contains(u'/') || name.contains(QChar(0)))
        return QObject::tr("A name cannot contain \"/\".");
    if (name == "."_L1 || name == ".."_L1)
        return QObject::tr("\"%1\" is not a name a file can have.").arg(name);
    if (name.toUtf8().size() > 255)
        return QObject::tr("That name is too long.");
    return {};
}

static QString taken(const QString &name) { return QObject::tr("Something named \"%1\" is already there.").arg(name); }

bool newFolder(const QString &dir, const QString &name, QString *error)
{
    if (const QString why = nameProblem(name); !why.isEmpty())
        return say(error, why);
    if (::mkdir(raw(dir + u'/' + name).constData(), 0777) == 0)
        return true;
    return say(error, errno == EEXIST ? taken(name) : QObject::tr("The folder could not be made."));
}

bool renameEntry(const QString &dir, const QString &name, const QString &newName, QString *error)
{
    if (const QString why = nameProblem(newName); !why.isEmpty())
        return say(error, why);
    if (!present(dir + u'/' + name))
        return say(error, QObject::tr("\"%1\" is no longer there.").arg(name));
    if (renameNoReplace(dir + u'/' + name, dir + u'/' + newName))
        return true;
    return say(error, errno == EEXIST ? taken(newName) : QObject::tr("\"%1\" could not be renamed.").arg(name));
}

bool copyEntry(const QString &from, const QString &toDir, const QString &name, QString *error)
{
    if (const QString why = nameProblem(name); !why.isEmpty())
        return say(error, why);
    if (!present(from))
        return say(error, QObject::tr("\"%1\" is no longer there.").arg(from.section(u'/', -1)));
    const QString to = toDir + u'/' + name;
    if (present(to))
        return say(error, taken(name));
    const QFileInfo source(from);
    if (source.isDir() && !source.isSymLink()) {
        const QString inside = source.canonicalFilePath(), target = QFileInfo(toDir).canonicalFilePath();
        if (target == inside || target.startsWith(inside + u'/'))
            return say(error, QObject::tr("A folder cannot be copied into itself."));
    }
    // made whole under a name of its own, then given the real one
    const QString part = toDir + u"/.taos-copy-"_s + QUuid::createUuid().toString(QUuid::Id128);
    if (!copyTree(from, part, error)) {
        discard(part);
        return false;
    }
    if (renameNoReplace(part, to))
        return true;
    const bool there = errno == EEXIST;
    discard(part);
    return say(error, there ? taken(name) : QObject::tr("\"%1\" could not be copied.").arg(name));
}

bool moveToBin(const QString &path, QString *error)
{
    const QString name = path.section(u'/', -1);
    if (!present(path))
        return say(error, QObject::tr("\"%1\" is no longer there.").arg(name));
    // Qt does not make the home trash: a fresh account would refuse every bin
    const QString trash = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + u"/Trash"_s;
    if (!QFileInfo(trash + u"/files"_s).isDir() || !QFileInfo(trash + u"/info"_s).isDir()) {
        QDir().mkpath(trash + u"/files"_s);
        QDir().mkpath(trash + u"/info"_s);
        QFile::setPermissions(trash, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
    }
    if (!QFile::moveToTrash(path))
        return say(error, QObject::tr("\"%1\" could not be moved to the bin.").arg(name));
    return true;
}

} // namespace Taos::FilesApp
