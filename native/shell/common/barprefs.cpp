// SPDX-License-Identifier: AGPL-3.0-or-later
#include "barprefs.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>

namespace {
constexpr qint64 kMaxBytes = 64 * 1024;

QJsonObject read(const QString &path) {
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly) || f.size() > kMaxBytes) return {};
    return QJsonDocument::fromJson(f.readAll()).object();
}
}  // namespace

BarPrefs::BarPrefs(const QString &path, QObject *parent)
    : QObject(parent),
      m_path(path.isEmpty() ? QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/taos/bar.json")
                            : path) {
    connect(&m_watcher, &QFileSystemWatcher::fileChanged, this, &BarPrefs::load);
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, &BarPrefs::load);
    load();
}

// The folder too: a file written by rename is a new file. The folder is made so that the first write is seen.
void BarPrefs::watch() {
    const QString dir = QFileInfo(m_path).path();
    QDir().mkpath(dir);
    if (!m_watcher.directories().contains(dir)) m_watcher.addPath(dir);
    if (QFile::exists(m_path) && !m_watcher.files().contains(m_path)) m_watcher.addPath(m_path);
}

void BarPrefs::load() {
    watch();
    const QJsonObject o = read(m_path);
    const bool menu = o.value(QStringLiteral("globalMenu")).toBool(true);
    const bool icons = o.value(QStringLiteral("statusIcons")).toBool(true);
    QStringList order;
    const QJsonArray a = o.value(QStringLiteral("statusOrder")).toArray();
    for (const QJsonValue &v : a)
        if (v.isString() && order.size() < 64) order << v.toString().left(80);
    if (menu == m_menu && icons == m_icons && order == m_order) return;
    m_menu = menu;
    m_icons = icons;
    m_order = order;
    emit changed();
}

// Other keys in the file stay as they are.
void BarPrefs::save(const QString &key, const QJsonValue &value) {
    watch();
    QJsonObject o = read(m_path);
    o.insert(key, value);
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly)) return;
    f.write(QJsonDocument(o).toJson());
    if (f.commit()) load();
}

void BarPrefs::setGlobalMenu(bool on) { if (on != m_menu) save(QStringLiteral("globalMenu"), on); }
void BarPrefs::setStatusIcons(bool on) { if (on != m_icons) save(QStringLiteral("statusIcons"), on); }
void BarPrefs::setStatusOrder(const QStringList &order) {
    if (order != m_order) save(QStringLiteral("statusOrder"), QJsonArray::fromStringList(order));
}

void BarPrefs::move(const QStringList &shown, const QString &id, int delta) {
    QStringList order = shown;
    const qsizetype from = order.indexOf(id), to = from + delta;
    if (from < 0 || to < 0 || to >= order.size()) return;
    order.swapItemsAt(from, to);
    for (const QString &kept : std::as_const(m_order))
        if (!order.contains(kept)) order << kept;  // programs that are not running keep their place behind
    setStatusOrder(order);
}
