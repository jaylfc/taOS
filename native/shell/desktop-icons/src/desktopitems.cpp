// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopitems.h"

#include <QCollator>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QMimeDatabase>
#include <QStandardPaths>
#include <algorithm>

#include "desktopentry.h"
#include "iconsettings.h"

namespace {
constexpr qint64 kThumbLimit = 40 * 1024 * 1024;   // larger images get the generic icon (decoding would stall the UI)

DesktopItem fromFile(const QFileInfo &fi, const QMimeDatabase &db) {
    DesktopItem it;
    it.fileName = fi.fileName();
    it.key = QStringLiteral("file:") + it.fileName;
    it.name = it.fileName;
    it.path = fi.absoluteFilePath();
    it.mtime = fi.lastModified().toMSecsSinceEpoch();
    if (fi.isDir()) {
        it.kind = QStringLiteral("folder");
        it.iconName = QStringLiteral("folder");
        it.description = QObject::tr("Folder");
        it.mime = QStringLiteral("inode/directory");
        it.size = QDir(it.path).entryList(QDir::AllEntries | QDir::NoDotAndDotDot | QDir::Hidden).size();
        return it;
    }
    it.size = fi.size();
    const QMimeType mt = db.mimeTypeForFile(fi);
    it.mime = mt.name();
    if (fi.suffix() == u"desktop") {
        QFile f(it.path);
        DesktopEntry e;
        if (f.open(QIODevice::ReadOnly) && Desktop::parse(f.readAll(), fi.completeBaseName(), &e) && !e.name.isEmpty()) {
            it.kind = QStringLiteral("launcher");
            it.name = e.name;
            // "|" adds a fallback: an app icon the theme lacks shows taOS's generic app tile, not a document (the icon
            // themes' own generic app art uses SVG features Qt draws as a black square).
            const QString generic = QStringLiteral(":/taos/desktop-icons/icons/app.svg");
            it.iconName = e.icon.isEmpty() ? generic : e.icon + u'|' + generic;
            it.description = QObject::tr("Launcher for %1").arg(e.name);
            return it;
        }
    }
    it.kind = QStringLiteral("file");
    it.iconName = mt.iconName();
    // Without a description in the mime database the comment is just the type's name ("text/plain"): say
    // "TXT file" instead, which a person can read.
    const bool named = !mt.comment().isEmpty() && mt.comment() != mt.name();
    it.description = named ? mt.comment() : fi.suffix().isEmpty() ? QObject::tr("File") : QObject::tr("%1 file").arg(fi.suffix().toUpper());
    it.description[0] = it.description.at(0).toUpper();
    if (mt.name().startsWith(u"image/") && it.size > 0 && it.size < kThumbLimit) it.thumbnail = it.path;
    return it;
}
}  // namespace

QString DesktopItems::desktopDir() {
    const QString env = qEnvironmentVariable("TAOS_DESKTOP_DIR");
    if (!env.isEmpty()) return QDir::cleanPath(env);
    return QStandardPaths::writableLocation(QStandardPaths::DesktopLocation);
}

QString DesktopItems::trashDir() {
    QString base = qEnvironmentVariable("XDG_DATA_HOME");
    if (base.isEmpty()) base = QDir::homePath() + QStringLiteral("/.local/share");
    return base + QStringLiteral("/Trash");
}

int DesktopItems::trashCount() {
    const QDir d(trashDir() + QStringLiteral("/files"));
    if (!d.exists()) return 0;   // no trash folder yet: nothing was ever trashed
    if (!d.isReadable()) return -1;
    return d.entryList(QDir::AllEntries | QDir::NoDotAndDotDot | QDir::Hidden | QDir::System).size();
}

QVector<DesktopItem> DesktopItems::scan(const IconSettings &s) {
    QVector<DesktopItem> out;
    if (s.showHome) {
        DesktopItem h;
        h.key = QStringLiteral("home");
        h.kind = QStringLiteral("home");
        h.name = QObject::tr("Home");
        h.path = QDir::homePath();
        h.iconName = QStringLiteral("user-home");
        h.description = QObject::tr("Your home folder");
        h.mime = QStringLiteral("inode/directory");
        out << h;
    }
    if (s.showTrash) {
        DesktopItem t;
        t.key = QStringLiteral("trash");
        t.kind = QStringLiteral("trash");
        t.name = QObject::tr("Trash");
        t.path = trashDir() + QStringLiteral("/files");
        const int n = trashCount();
        t.size = n;
        // Bundled art: the icon themes' trash art uses SVG masks and filters that Qt's SVG renderer draws as a black square.
        t.iconName = n > 0 ? QStringLiteral(":/taos/desktop-icons/icons/trash-full.svg") : QStringLiteral(":/taos/desktop-icons/icons/trash.svg");
        t.description = n < 0 ? QObject::tr("Trash (cannot be read)") : n == 0 ? QObject::tr("Trash, empty")
                                                                                 : QObject::tr("Trash, %n item(s)", nullptr, n);
        out << t;
    }
    const QDir dir(desktopDir());
    QVector<DesktopItem> files;
    if (dir.exists()) {
        const QMimeDatabase db;
        const QFileInfoList list = dir.entryInfoList(QDir::AllEntries | QDir::NoDotAndDotDot | QDir::System);   // hidden files stay hidden
        for (const QFileInfo &fi : list) files << fromFile(fi, db);
    }
    sort(&files, s.sort);
    out << files;
    return out;
}

void DesktopItems::sort(QVector<DesktopItem> *items, const QString &by) {
    QCollator col;
    col.setCaseSensitivity(Qt::CaseInsensitive);
    col.setNumericMode(true);
    const auto folderFirst = [](const DesktopItem &a, const DesktopItem &b) {
        return (a.kind == u"folder") != (b.kind == u"folder") ? (a.kind == u"folder" ? -1 : 1) : 0;
    };
    std::stable_sort(items->begin(), items->end(), [&](const DesktopItem &a, const DesktopItem &b) {
        if (const int f = folderFirst(a, b)) return f < 0;
        if (by == u"date" && a.mtime != b.mtime) return a.mtime > b.mtime;   // newest first
        if (by == u"kind") {
            const int k = col.compare(a.description, b.description);
            if (k != 0) return k < 0;
        }
        return col.compare(a.name, b.name) < 0;
    });
}

int DesktopItems::find(const QVector<DesktopItem> &items, const QString &query) {
    if (query.isEmpty()) return -1;
    const QString abs = QDir::cleanPath(query);
    for (int i = 0; i < items.size(); ++i) {
        const DesktopItem &it = items.at(i);
        if (it.key == query || it.fileName == query || it.name == query || (!it.path.isEmpty() && it.path == abs)) return i;
    }
    for (int i = 0; i < items.size(); ++i) {
        const DesktopItem &it = items.at(i);
        if (it.fileName.compare(query, Qt::CaseInsensitive) == 0 || it.name.compare(query, Qt::CaseInsensitive) == 0) return i;
    }
    return -1;
}
