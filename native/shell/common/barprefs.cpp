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
#include <algorithm>

namespace {
constexpr qint64 kMaxBytes = 64 * 1024;
constexpr int kMaxIcons = 64;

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
    const bool foreign = o.value(QStringLiteral("foreignMenus")).toBool(false);
    QVariantMap names;
    const QJsonObject n = o.value(QStringLiteral("statusNames")).toObject();
    for (auto it = n.begin(); it != n.end() && names.size() < kMaxIcons; ++it)
        names.insert(it.key().left(80), it.value().toString().left(80));
    QStringList order;
    const QJsonArray a = o.value(QStringLiteral("statusOrder")).toArray();
    for (const QJsonValue &v : a)
        if (v.isString() && order.size() < kMaxIcons) order << v.toString().left(80);
    if (menu == m_menu && icons == m_icons && foreign == m_foreign && order == m_order && names == m_names) return;
    m_foreign = foreign;
    m_names = names;
    m_menu = menu;
    m_icons = icons;
    m_order = order;
    emit changed();
}

// Other keys in the file stay as they are.
void BarPrefs::save(const QJsonObject &values) {
    watch();
    QJsonObject o = read(m_path);
    for (auto it = values.begin(); it != values.end(); ++it) o.insert(it.key(), it.value());
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly)) return;
    f.write(QJsonDocument(o).toJson());
    if (f.commit()) load();
}

void BarPrefs::setGlobalMenu(bool on) { if (on != m_menu) save({{QStringLiteral("globalMenu"), on}}); }
void BarPrefs::setForeignMenus(bool on) { if (on != m_foreign) save({{QStringLiteral("foreignMenus"), on}}); }
void BarPrefs::setStatusIcons(bool on) { if (on != m_icons) save({{QStringLiteral("statusIcons"), on}}); }
void BarPrefs::setStatusOrder(const QStringList &order) {
    if (order != m_order) save({{QStringLiteral("statusOrder"), QJsonArray::fromStringList(order)}});
}

void BarPrefs::remember(const QVariantMap &running) {
    QStringList order = m_order;
    QVariantMap names = m_names;
    for (auto it = running.begin(); it != running.end(); ++it) {
        if (!order.contains(it.key())) {
            if (order.size() >= kMaxIcons) {
                const auto old = std::find_if(order.begin(), order.end(), [&](const QString &id) { return !running.contains(id); });
                if (old == order.end()) continue;
                order.erase(old);
            }
            order << it.key();
        }
        names.insert(it.key(), it.value());
    }
    for (const QString &id : names.keys())
        if (!order.contains(id)) names.remove(id);
    if (order == m_order && names == m_names) return;
    save({{QStringLiteral("statusOrder"), QJsonArray::fromStringList(order)},
          {QStringLiteral("statusNames"), QJsonObject::fromVariantMap(names)}});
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
