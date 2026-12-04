// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pluginregistry.h"

#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>
#include <QTemporaryDir>

PluginRegistry::Paths PluginRegistry::Paths::defaults() {
    const QString data = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    const QString config = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation);
    return {data + QStringLiteral("/taos/plugins"), data + QStringLiteral("/taos/plugin-data"), config + QStringLiteral("/taos/plugins.json")};
}

PluginRegistry::PluginRegistry(const Paths &paths, QObject *parent) : QObject(parent), m_paths(paths) {
    m_settle.setSingleShot(true);
    m_settle.setInterval(150);
    connect(&m_settle, &QTimer::timeout, this, &PluginRegistry::reload);
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, &m_settle, qOverload<>(&QTimer::start));
    connect(&m_watch, &QFileSystemWatcher::fileChanged, &m_settle, qOverload<>(&QTimer::start));
    reload();
}

void PluginRegistry::watch() {
    QDir().mkpath(m_paths.root);
    QDir().mkpath(QFileInfo(m_paths.stateFile).absolutePath());
    m_watch.addPath(m_paths.root);
    m_watch.addPath(QFileInfo(m_paths.stateFile).absolutePath());
    if (QFileInfo::exists(m_paths.stateFile)) m_watch.addPath(m_paths.stateFile);
}

QString PluginRegistry::pathFor(const QString &id) const {
    if (!PluginApi::validId(id)) return {};
    const QString root = QDir(m_paths.root).canonicalPath().isEmpty() ? QDir::cleanPath(m_paths.root) : QDir(m_paths.root).canonicalPath();
    const QString p = QDir::cleanPath(root + QLatin1Char('/') + id);
    if (!p.startsWith(root + QLatin1Char('/'))) return {};
    return p;
}

QString PluginRegistry::dataDir(const QString &id) const {
    return PluginApi::validId(id) ? QDir::cleanPath(m_paths.dataRoot + QLatin1Char('/') + id) : QString();
}

QVariantMap PluginRegistry::readState() const {
    QFile f(m_paths.stateFile);
    if (!f.open(QIODevice::ReadOnly)) return {};
    return QJsonDocument::fromJson(f.readAll()).object().toVariantMap();
}

bool PluginRegistry::writeState(const QVariantMap &s, QString *error) {
    QDir().mkpath(QFileInfo(m_paths.stateFile).absolutePath());
    QSaveFile f(m_paths.stateFile);
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(QJsonObject::fromVariantMap(s)).toJson()) < 0 || !f.commit()) {
        if (error) *error = tr("Could not save the plugin settings (%1).").arg(f.errorString());
        return false;
    }
    if (!m_watch.files().contains(m_paths.stateFile) && !m_watch.directories().isEmpty()) m_watch.addPath(m_paths.stateFile);
    return true;
}

void PluginRegistry::reload() {
    const QVariantMap state = readState();
    const QStringList off = state.value(QStringLiteral("disabled")).toStringList();
    const QVariantMap notices = state.value(QStringLiteral("notices")).toMap();
    QList<Entry> out;
    const QDir root(m_paths.root);
    for (const QFileInfo &fi : root.entryInfoList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
        if (fi.isSymLink() || fi.fileName().startsWith(QLatin1Char('.'))) continue;  // a half-done install, or a link
        if (!PluginApi::validId(fi.fileName())) continue;  // not something this registry made
        Entry e;
        e.id = fi.fileName();
        e.dir = fi.absoluteFilePath();
        e.manifest = PluginManifest::load(e.dir);
        // The folder decides who it is: a folder whose manifest names another plugin is damaged, and is
        // never listed, matched or removed as that other plugin.
        if (e.manifest.id != e.id) {
            e.manifest.errors << tr("the folder is not named after the plugin id");
            e.manifest.name = e.id;
        }
        e.switchedOn = !off.contains(e.id);
        if (!e.manifest.valid())
            e.notice = tr("%1 is damaged and was switched off: %2").arg(e.id, e.manifest.errors.first());
        else if (!e.manifest.apiSupported())
            e.notice = tr("%1 needs an update: it was made for a newer or older taOS (plugin API %2, this taOS has %3.%4). It is switched off and its data is kept.")
                           .arg(e.manifest.name, e.manifest.taosApi).arg(PluginApi::kMajor).arg(PluginApi::kMinor);
        else if (!e.switchedOn)
            e.notice = notices.value(e.id).toString();
        e.enabled = e.manifest.valid() && e.manifest.apiSupported() && e.switchedOn;
        out << e;
    }
    m_entries = out;
    emit changed();
}

const PluginRegistry::Entry *PluginRegistry::find(const QString &id) const {
    for (const Entry &e : m_entries)
        if (e.id == id) return &e;
    return nullptr;
}

namespace {
// Copies a package, refusing links and anything that is not a plain file or folder.
bool copyTree(const QString &from, const QString &to, QString *error) {
    QDir().mkpath(to);
    QDirIterator it(from, QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot, QDirIterator::Subdirectories);
    while (it.hasNext()) {
        it.next();
        const QFileInfo fi = it.fileInfo();
        const QString rel = QDir(from).relativeFilePath(fi.absoluteFilePath());
        if (fi.isSymLink()) { *error = QObject::tr("The package has a link (%1); plugins may not contain links.").arg(rel); return false; }
        if (fi.isDir()) { QDir().mkpath(to + QLatin1Char('/') + rel); continue; }
        if (!fi.isFile()) { *error = QObject::tr("The package has something that is not a file (%1).").arg(rel); return false; }
        const QString dst = to + QLatin1Char('/') + rel;
        if (!QFile::copy(fi.absoluteFilePath(), dst)) { *error = QObject::tr("Could not copy %1.").arg(rel); return false; }
        QFile::setPermissions(dst, fi.permissions());
    }
    return true;
}
}  // namespace

bool PluginRegistry::install(const QString &packageDir, QString *error) {
    QString err;
    auto fail = [&](const QString &e) { if (error) *error = e; return false; };
    if (QFileInfo(packageDir).isSymLink() || !QFileInfo(packageDir).isDir()) return fail(tr("%1 is not a plugin folder.").arg(packageDir));
    const PluginManifest m = PluginManifest::load(packageDir);
    if (!m.valid()) return fail(tr("This plugin cannot be installed: %1").arg(m.errors.join(QStringLiteral("; "))));
    const QString dest = pathFor(m.id);
    if (dest.isEmpty()) return fail(tr("The plugin id is not safe."));
    QDir().mkpath(m_paths.root);
    // Copy beside the final place, then swap in: a failed copy never leaves half a plugin.
    QTemporaryDir tmp(m_paths.root + QStringLiteral("/.install-XXXXXX"));
    if (!tmp.isValid()) return fail(tr("Could not write to %1.").arg(m_paths.root));
    const QString staged = tmp.path() + QStringLiteral("/pkg");
    if (!copyTree(packageDir, staged, &err)) return fail(err);
    const PluginManifest copied = PluginManifest::load(staged);
    if (!copied.valid() || copied.id != m.id) return fail(tr("The copied plugin did not check out: %1").arg(copied.errors.join(QStringLiteral("; "))));
    const QString old = tmp.path() + QStringLiteral("/old");
    if (QFileInfo::exists(dest) && !QDir().rename(dest, old)) return fail(tr("Could not replace the installed copy of %1.").arg(m.id));
    if (!QDir().rename(staged, dest)) {
        if (QFileInfo::exists(old)) QDir().rename(old, dest);
        return fail(tr("Could not put %1 in place.").arg(m.id));
    }
    reload();
    return true;
}

bool PluginRegistry::remove(const QString &id, QString *error) {
    const QString dir = pathFor(id);
    if (dir.isEmpty()) { if (error) *error = tr("\"%1\" is not a plugin id.").arg(id); return false; }
    if (!QFileInfo(dir).isDir() || QFileInfo(dir).isSymLink()) { if (error) *error = tr("%1 is not installed.").arg(id); return false; }
    emit aboutToRemove(id);  // the supervisor stops its engine first
    if (!QDir(dir).removeRecursively()) { if (error) *error = tr("Could not delete %1.").arg(dir); return false; }
    const QString data = dataDir(id);
    if (!data.isEmpty() && QFileInfo(data).isDir() && !QFileInfo(data).isSymLink() && !QDir(data).removeRecursively()) {
        if (error) *error = tr("Removed, but its data folder %1 could not be deleted.").arg(data);
        reload();
        return false;
    }
    QVariantMap s = readState();
    QStringList off = s.value(QStringLiteral("disabled")).toStringList();
    QVariantMap notices = s.value(QStringLiteral("notices")).toMap();
    if (off.removeAll(id) || notices.remove(id)) {
        s[QStringLiteral("disabled")] = off;
        s[QStringLiteral("notices")] = notices;
        if (!writeState(s, error)) { reload(); return false; }
    }
    reload();
    return true;
}

bool PluginRegistry::setEnabled(const QString &id, bool on, QString *error) {
    if (!find(id)) { if (error) *error = tr("%1 is not installed.").arg(id); return false; }
    QVariantMap s = readState();
    QStringList off = s.value(QStringLiteral("disabled")).toStringList();
    QVariantMap notices = s.value(QStringLiteral("notices")).toMap();
    off.removeAll(id);
    notices.remove(id);
    if (!on) off << id;
    s[QStringLiteral("disabled")] = off;
    s[QStringLiteral("notices")] = notices;
    if (!writeState(s, error)) return false;
    reload();
    return true;
}

void PluginRegistry::disableWithNotice(const QString &id, const QString &notice) {
    QVariantMap s = readState();
    QStringList off = s.value(QStringLiteral("disabled")).toStringList();
    if (!off.contains(id)) off << id;
    QVariantMap notices = s.value(QStringLiteral("notices")).toMap();
    notices[id] = notice;
    s[QStringLiteral("disabled")] = off;
    s[QStringLiteral("notices")] = notices;
    writeState(s, nullptr);
    reload();
}
