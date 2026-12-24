// SPDX-License-Identifier: AGPL-3.0-or-later
#include "widgetconfig.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>

namespace WidgetConfig {

QString path() {
    const QString o = qEnvironmentVariable("TAOS_OVERVIEW_CONFIG");
    if (!o.isEmpty()) return o;
    QString base = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (base.isEmpty()) base = QDir::homePath() + QStringLiteral("/.config");
    return base + QStringLiteral("/taos/overview.json");
}

QStringList builtins() {
    return {QStringLiteral("clock"), QStringLiteral("attention"), QStringLiteral("machine"), QStringLiteral("agents"),
            QStringLiteral("cluster"), QStringLiteral("apps"), QStringLiteral("storage"), QStringLiteral("actions")};
}

QString title(const QString &id) {
    if (id == QLatin1String("clock")) return QStringLiteral("Clock and weather");
    if (id == QLatin1String("attention")) return QStringLiteral("Needs you");
    if (id == QLatin1String("machine")) return QStringLiteral("This computer");
    if (id == QLatin1String("agents")) return QStringLiteral("Agents");
    if (id == QLatin1String("cluster")) return QStringLiteral("Cluster");
    if (id == QLatin1String("apps")) return QStringLiteral("Running apps");
    if (id == QLatin1String("storage")) return QStringLiteral("Storage and backup");
    if (id == QLatin1String("actions")) return QStringLiteral("Quick actions");
    return QString();
}

static QJsonObject readObj(const QString &p, bool *broken) {
    *broken = false;
    QFile f(p);
    if (!f.open(QIODevice::ReadOnly)) return {};
    const QJsonDocument d = QJsonDocument::fromJson(f.readAll());
    if (!d.isObject()) { *broken = true; return {}; }
    return d.object();
}

QStringList visible(const QString &p) {
    bool broken = false;
    const QJsonObject o = readObj(p, &broken);
    QStringList hidden;
    for (const QJsonValue &v : o.value(QStringLiteral("widgets")).toArray()) {
        const QJsonObject w = v.toObject();
        if (w.value(QStringLiteral("visible")).isBool() && !w.value(QStringLiteral("visible")).toBool())
            hidden << w.value(QStringLiteral("id")).toString();
    }
    QStringList out;
    for (const QString &id : builtins())
        if (!hidden.contains(id)) out << id;
    return out;
}

bool setVisible(const QString &p, const QString &id, bool on, QString *error) {
    if (title(id).isEmpty()) {
        if (error) *error = QStringLiteral("unknown widget '%1' (known: %2)").arg(id, builtins().join(QStringLiteral(", ")));
        return false;
    }
    bool broken = false;
    QJsonObject o = readObj(p, &broken);
    if (broken) {
        if (error) *error = QStringLiteral("%1 is not a JSON object; not changing it").arg(p);
        return false;
    }
    QJsonArray ws = o.value(QStringLiteral("widgets")).toArray();
    bool found = false;
    for (int i = 0; i < ws.size(); ++i) {
        QJsonObject w = ws.at(i).toObject();
        if (w.value(QStringLiteral("id")).toString() != id) continue;
        w.insert(QStringLiteral("visible"), on);
        ws.replace(i, w);
        found = true;
    }
    if (!found) ws.append(QJsonObject{{QStringLiteral("id"), id}, {QStringLiteral("visible"), on}});
    o.insert(QStringLiteral("version"), 1);
    o.insert(QStringLiteral("widgets"), ws);
    QDir().mkpath(QFileInfo(p).absolutePath());
    QSaveFile f(p);
    f.setDirectWriteFallback(false);
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(o).toJson(QJsonDocument::Indented)) < 0 || !f.commit()) {
        if (error) *error = QStringLiteral("cannot save %1").arg(p);
        return false;
    }
    return true;
}

}  // namespace WidgetConfig

WidgetConfigWatch::WidgetConfigWatch(QObject *parent) : QObject(parent), m_path(WidgetConfig::path()) {
    m_visible = WidgetConfig::visible(m_path);
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(50);
    connect(&m_debounce, &QTimer::timeout, this, &WidgetConfigWatch::reload);
    connect(&m_watch, &QFileSystemWatcher::fileChanged, this, [this] { m_debounce.start(); });
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { m_debounce.start(); });
    rewatch();
}

void WidgetConfigWatch::rewatch() {
    const QString dir = QFileInfo(m_path).absolutePath();
    QDir().mkpath(dir);
    if (!m_watch.directories().contains(dir)) m_watch.addPath(dir);
    if (QFileInfo::exists(m_path) && !m_watch.files().contains(m_path)) m_watch.addPath(m_path);
}

void WidgetConfigWatch::reload() {
    rewatch();
    const QStringList v = WidgetConfig::visible(m_path);
    if (v == m_visible) return;
    m_visible = v;
    emit changed();
}
