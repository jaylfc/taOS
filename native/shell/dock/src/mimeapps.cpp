// SPDX-License-Identifier: AGPL-3.0-or-later
#include "mimeapps.h"

#include <QDir>
#include <QMimeDatabase>
#include <QFile>
#include <QSet>

#include "desktopentry.h"

namespace {
QStringList splitEnv(const char *var, const QString &def) {
    const QString v = qEnvironmentVariable(var);
    return (v.isEmpty() ? def : v).split(u':', Qt::SkipEmptyParts);
}

// The ids under `group` for `mime` in an ini-like file ("mime=a.desktop;b.desktop;").
QStringList idsIn(const QString &file, const QString &group, const QString &mime) {
    QFile f(file);
    if (!f.open(QIODevice::ReadOnly)) return {};
    QStringList out;
    bool in = false;
    const QString header = u'[' + group + u']';
    while (!f.atEnd()) {
        const QString line = QString::fromUtf8(f.readLine()).trimmed();
        if (line.startsWith(u'[')) { in = line == header; continue; }
        if (!in) continue;
        const int eq = line.indexOf(u'=');
        if (eq <= 0 || line.left(eq).trimmed() != mime) continue;
        out << line.mid(eq + 1).split(u';', Qt::SkipEmptyParts);
    }
    return out;
}

bool loadEntry(const QStringList &appDirs, const QString &id, DesktopEntry *e) {
    for (const QString &d : appDirs) {
        QFile f(d + u'/' + id);
        if (!f.open(QIODevice::ReadOnly)) continue;
        if (!Desktop::parse(f.readAll(), id.chopped(8), e)) return false;
        return !e->hidden && !e->name.isEmpty();
    }
    return false;
}

QStringList defaultConfigDirs() {
    QString home = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (home.isEmpty()) home = QDir::homePath() + QStringLiteral("/.config");
    return QStringList{home} + splitEnv("XDG_CONFIG_DIRS", QStringLiteral("/etc/xdg"));
}

// The spec's order: the config folders, then the application folders; in each the desktop's own list first.
QStringList listsIn(const QStringList &configDirs, const QStringList &appDirs) {
    QStringList out;
    for (const QString &d : configDirs + appDirs) {
        for (const QString &desktop : MimeApps::desktopNames()) out << d + u'/' + desktop + QStringLiteral("-mimeapps.list");
        out << d + QStringLiteral("/mimeapps.list");
    }
    return out;
}
}  // namespace

QStringList MimeApps::desktopNames() {
    QStringList out;
    for (const QString &name : qEnvironmentVariable("XDG_CURRENT_DESKTOP").toLower().split(u':', Qt::SkipEmptyParts))
        if (!out.contains(name)) out << name;
    return out;
}

QStringList MimeApps::lists() { return listsIn(defaultConfigDirs(), Desktop::defaultDirs()); }

// A type with no app of its own uses its parents' apps (text/markdown opens in what opens text/plain), as gio does.
QVector<MimeApp> MimeApps::forType(const QString &mime, const QStringList &dataDirs, const QStringList &configDirs) {
    QStringList types{mime};
    const QMimeType t = QMimeDatabase().mimeTypeForName(mime);
    if (t.isValid()) types << t.allAncestors();
    for (const QString &m : std::as_const(types)) {
        const QVector<MimeApp> apps = forExactType(m, dataDirs, configDirs);
        if (!apps.isEmpty()) return apps;
    }
    return {};
}

QVector<MimeApp> MimeApps::forExactType(const QString &mime, const QStringList &dataDirsIn, const QStringList &configDirsIn) {
    QStringList dataDirs = dataDirsIn, configDirs = configDirsIn;
    if (dataDirs.isEmpty()) {
        QString home = qEnvironmentVariable("XDG_DATA_HOME");
        if (home.isEmpty()) home = QDir::homePath() + QStringLiteral("/.local/share");
        dataDirs = QStringList{home} + splitEnv("XDG_DATA_DIRS", QStringLiteral("/usr/local/share:/usr/share"));
    }
    if (configDirs.isEmpty()) configDirs = defaultConfigDirs();
    QStringList appDirs;
    for (const QString &d : dataDirs) appDirs << d + QStringLiteral("/applications");
    const QStringList lists = listsIn(configDirs, appDirs);

    QSet<QString> removed;
    QStringList order;
    QString def;
    for (const QString &l : lists) {
        for (const QString &id : idsIn(l, QStringLiteral("Removed Associations"), mime)) removed.insert(id);
        const QStringList d = idsIn(l, QStringLiteral("Default Applications"), mime);
        if (def.isEmpty() && !d.isEmpty()) def = d.first();
        order << d << idsIn(l, QStringLiteral("Added Associations"), mime);
    }
    for (const QString &d : appDirs) order << idsIn(d + QStringLiteral("/mimeinfo.cache"), QStringLiteral("MIME Cache"), mime);

    QVector<MimeApp> out;
    QSet<QString> seen;
    for (const QString &id : std::as_const(order)) {
        if (seen.contains(id) || removed.contains(id) || !id.endsWith(u".desktop")) continue;
        seen.insert(id);
        DesktopEntry e;
        if (!loadEntry(appDirs, id, &e)) continue;
        MimeApp a{id, e.name, e.icon, false};
        out << a;
    }
    // The default first: the named default when it is installed, else the first association.
    for (int i = 0; i < out.size(); ++i)
        if (out.at(i).id == def) { out.move(i, 0); break; }
    if (!out.isEmpty()) out[0].isDefault = true;
    return out;
}

QString MimeApps::fileManager(const QStringList &dataDirs, const QStringList &configDirs) {
    const QVector<MimeApp> apps = forExactType(QStringLiteral("inode/directory"), dataDirs, configDirs);
    QStringList dirs = dataDirs;
    if (dirs.isEmpty()) {
        QString home = qEnvironmentVariable("XDG_DATA_HOME");
        if (home.isEmpty()) home = QDir::homePath() + QStringLiteral("/.local/share");
        dirs = QStringList{home} + splitEnv("XDG_DATA_DIRS", QStringLiteral("/usr/local/share:/usr/share"));
    }
    QStringList appDirs;
    for (const QString &d : std::as_const(dirs)) appDirs << d + QStringLiteral("/applications");
    for (const MimeApp &a : apps) {
        DesktopEntry e;
        if (loadEntry(appDirs, a.id, &e) && e.categories.contains(QStringLiteral("FileManager"))) return a.id;
    }
    return QString();
}
