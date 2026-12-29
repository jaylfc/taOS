// SPDX-License-Identifier: AGPL-3.0-or-later
#include "iconwatch.h"

#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QHash>
#include <QIcon>
#include <QStandardPaths>

namespace taos {
namespace {
int g_revision = 0;
// Fixed seed, so the same names always hash the same way.
constexpr size_t kNameSeed = 0x9e3779b9u;
}

int IconWatch::revision() { return g_revision; }

QString IconWatch::url(const QString &imageUrl) {
    return g_revision == 0 ? imageUrl : imageUrl + QStringLiteral("?r=") + QString::number(g_revision);
}

QString IconWatch::plainId(const QString &providerId) {
    const int at = providerId.lastIndexOf(QLatin1String("?r="));
    return at < 0 ? providerId : providerId.left(at);
}

IconWatch::IconWatch(const QStringList &appDirs, QObject *parent) : QObject(parent), m_appDirs(appDirs) {
    m_settle.setSingleShot(true);
    m_settle.setInterval(400);   // an install writes several files; look once it settles
    connect(&m_settle, &QTimer::timeout, this, &IconWatch::check);
    // start, not restart: a folder that is written all the time must not put the look off for ever
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { if (!m_settle.isActive()) m_settle.start(); });
    rewatch();
    m_stamp = stamp();
}

QStringList IconWatch::folders() const {
    QStringList roots;
    for (const QString &p : QIcon::themeSearchPaths())
        if (!p.startsWith(u':')) roots << p;
    QStringList out = m_appDirs + QStandardPaths::standardLocations(QStandardPaths::ApplicationsLocation);
    for (const QString &d : QStandardPaths::standardLocations(QStandardPaths::GenericDataLocation)) {
        roots << d + QStringLiteral("/icons");
        out << d + QStringLiteral("/pixmaps");
    }
    roots.removeDuplicates();
    QStringList themes{QStringLiteral("hicolor"), QIcon::themeName(), QIcon::fallbackThemeName()};
    themes.removeAll(QString());
    themes.removeDuplicates();
    for (const QString &root : std::as_const(roots)) {
        out << root;
        for (const QString &t : std::as_const(themes)) {
            const QDir theme(root + u'/' + t);
            out << theme.path();
            // <size> and <size>/apps: a file dropped in without the cache or the top folder being renewed
            for (const QString &size : theme.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
                out << theme.filePath(size);
                const QString apps = theme.filePath(size) + QStringLiteral("/apps");
                if (QFileInfo(apps).isDir()) out << apps;
            }
        }
    }
    out.removeDuplicates();
    return out;
}

QString IconWatch::stamp() const {
    QString s;
    for (const QString &f : folders()) {
        const QFileInfo info(f);
        if (!info.isDir()) continue;
        // The time moves in steps of a few milliseconds, and a copy can set it back, so two icons in the same step
        // share a time. The names are what still differ. Hidden entries are left out.
        const QStringList names = QDir(f).entryList(QDir::Files | QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);
        size_t hash = kNameSeed;
        for (const QString &name : names)
            hash = qHash(name, hash);
        s += f + u'@' + QString::number(info.lastModified().toMSecsSinceEpoch())
             + u'#' + QString::number(names.size()) + u':' + QString::number(qulonglong(hash)) + u'\n';
    }
    return s;
}

// A folder that does not exist yet is watched through its nearest existing parent, so the first icon installed
// for a person is noticed too.
void IconWatch::rewatch() {
    QStringList want;
    for (const QString &f : folders()) {
        QString d = f;
        while (!QFileInfo(d).isDir()) {
            const QString up = QFileInfo(d).path();
            if (up == d) break;
            d = up;
        }
        if (d != QLatin1String("/") && QFileInfo(d).isDir()) want << d;
    }
    want.removeDuplicates();
    const QStringList have = m_watch.directories();
    QStringList add, gone;
    for (const QString &w : std::as_const(want)) if (!have.contains(w)) add << w;
    for (const QString &h : have) if (!want.contains(h)) gone << h;
    if (!gone.isEmpty()) m_watch.removePaths(gone);
    if (!add.isEmpty()) m_watch.addPaths(add);
}

void IconWatch::check() {
    rewatch();
    const QString now = stamp();
    if (now == m_stamp) return;
    // Forget the theme folders and their caches. Roots that did not exist at start join the list.
    QStringList paths = QIcon::themeSearchPaths();
    for (const QString &d : QStandardPaths::standardLocations(QStandardPaths::GenericDataLocation)) {
        const QString icons = d + QStringLiteral("/icons");
        const int resources = paths.indexOf(QStringLiteral(":/icons"));
        if (!paths.contains(icons) && QFileInfo(icons).isDir()) paths.insert(resources < 0 ? paths.size() : resources, icons);
    }
    QIcon::setThemeSearchPaths(paths);
    m_stamp = stamp();
    ++g_revision;
    emit changed();
}

}  // namespace taos
