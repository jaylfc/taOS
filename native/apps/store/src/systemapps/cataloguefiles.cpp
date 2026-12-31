// SPDX-License-Identifier: AGPL-3.0-or-later
#include "cataloguefiles.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QStandardPaths>

using namespace Qt::StringLiterals;

namespace Taos::Store {

namespace {

// Only these three levels: a Flatpak folder holds hundreds of thousands of files of installed programs.
QStringList flathubFiles(const QString &root)
{
    QStringList out;
    const QDir top(root + u"/appstream"_s);
    for (const QString &remote : top.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        const QDir arches(top.filePath(remote));
        for (const QString &arch : arches.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
            const QString active = arches.filePath(arch) + u"/active/"_s;
            for (const QString &name : {u"appstream.xml.gz"_s, u"appstream.xml"_s}) {   // the same content twice
                if (!QFileInfo::exists(active + name)) continue;
                out << QDir::cleanPath(active + name);
                break;
            }
        }
    }
    return out;
}

QStringList debianFiles(const QString &folder)
{
    QStringList out;
    const QDir dir(folder);
    for (const QString &name : dir.entryList({u"*dep11_Components*.yml"_s, u"*dep11_Components*.yml.gz"_s}, QDir::Files))
        out << dir.absoluteFilePath(name);
    return out;
}

} // namespace

QStringList defaultFlatpakRoots()
{
    return {QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + u"/flatpak"_s, u"/var/lib/flatpak"_s};
}

// Both folders name the same files, so only one of them is read.
QStringList defaultDebianRoots()
{
    const QString prepared = u"/var/lib/swcatalog/yaml"_s;
    return {debianFiles(prepared).isEmpty() ? u"/var/lib/apt/lists"_s : prepared};
}

CatalogueFiles findCatalogues(const QStringList &flatpakRoots, const QStringList &debianRoots)
{
    CatalogueFiles files;
    for (const QString &root : flatpakRoots) files.flathub += flathubFiles(root);
    for (const QString &root : debianRoots) files.debian += debianFiles(root);
    files.flathub.removeDuplicates();
    files.debian.removeDuplicates();
    return files;
}

QByteArray fingerprint(const CatalogueFiles &files)
{
    QStringList lines;
    for (const QString &path : files.flathub + files.debian) {
        const QFileInfo file(path);
        // Flatpak gives every file the same date; the folder behind its "active" link is named after the version.
        lines << u"%1|%2|%3\n"_s.arg(file.canonicalFilePath()).arg(file.size()).arg(file.lastModified().toMSecsSinceEpoch());
    }
    lines.sort();
    return QCryptographicHash::hash(lines.join(QString()).toUtf8(), QCryptographicHash::Sha256);
}

} // namespace Taos::Store
