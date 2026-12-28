// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockconfig.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>

namespace DockConfigFile {

QString userPath() {
    const QString o = qEnvironmentVariable("TAOS_DOCK_CONFIG");
    if (!o.isEmpty()) return o;
    QString base = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (base.isEmpty()) base = QDir::homePath() + QStringLiteral("/.config");
    return base + QStringLiteral("/taos/dock.json");
}

bool validPosition(const QString &v) { return v == QLatin1String("bottom") || v == QLatin1String("left") || v == QLatin1String("right"); }
bool validSize(const QString &v) { return v == QLatin1String("small") || v == QLatin1String("medium") || v == QLatin1String("large"); }
bool validOutputs(const QString &v) { return v == QLatin1String("primary") || v == QLatin1String("all"); }

bool parseBool(const QString &v, bool *out) {
    const QString s = v.trimmed().toLower();
    if (s == QLatin1String("true") || s == QLatin1String("on") || s == QLatin1String("yes") || s == QLatin1String("1")) { *out = true; return true; }
    if (s == QLatin1String("false") || s == QLatin1String("off") || s == QLatin1String("no") || s == QLatin1String("0")) { *out = false; return true; }
    return false;
}

bool read(const QString &path, DockConfig *out, QString *error) {
    *out = DockConfig();
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) { if (error) *error = f.errorString(); return false; }
    QJsonParseError pe;
    const QJsonDocument d = QJsonDocument::fromJson(f.readAll(), &pe);
    if (pe.error != QJsonParseError::NoError || !d.isObject()) {
        if (error) *error = pe.error != QJsonParseError::NoError ? pe.errorString() : QStringLiteral("not a JSON object");
        return false;
    }
    const QJsonObject o = d.object();
    const QString pos = o.value(QStringLiteral("position")).toString();
    if (validPosition(pos)) out->position = pos;
    out->attached = o.value(QStringLiteral("attached")).toBool(false);
    out->autohide = o.value(QStringLiteral("autohide")).toBool(false);
    const QString size = o.value(QStringLiteral("size")).toString();
    if (validSize(size)) out->size = size;
    out->magnify = o.value(QStringLiteral("magnify")).toBool(false);
    out->hideInTiling = o.value(QStringLiteral("hideInTiling")).toBool(true);
    const QString outs = o.value(QStringLiteral("outputs")).toString();
    if (validOutputs(outs)) out->outputs = outs;
    if (o.value(QStringLiteral("gap")).isDouble()) out->gap = qBound(0, o.value(QStringLiteral("gap")).toInt(), 24);
    if (o.contains(QStringLiteral("zones"))) {
        out->zonesSet = true;
        out->zones = DockZones::fromJson(o.value(QStringLiteral("zones")));
        out->statusMigrated = o.value(QStringLiteral("statusMigrated")).toBool(false);
        if (!out->statusMigrated) {
            const int si = DockZones::indexOf(out->zones, QStringLiteral("system"));
            if (si >= 0 && !out->zones[si].items.contains(QStringLiteral("status")))
                out->zones[si].items << QStringLiteral("status");
            out->statusMigrated = true;
        }
        out->appsFirstMigrated = o.value(QStringLiteral("appsFirstMigrated")).toBool(false);
        if (!out->appsFirstMigrated) {
            // One-time migration: an existing dock.json still holding the old default order
            // (system pinned open custom) moves over to apps-first (pinned open system custom);
            // any order a person has customised stays untouched.
            if (DockZones::summary(out->zones) == QLatin1String("system pinned open custom")) {
                const DockZone sys = out->zones.takeAt(0);
                out->zones.insert(2, sys);
            }
            out->appsFirstMigrated = true;
        }
        out->pillMigrated = o.value(QStringLiteral("pillMigrated")).toBool(false);
        if (!out->pillMigrated) {
            const int si = DockZones::indexOf(out->zones, QStringLiteral("system"));
            if (si >= 0 && !out->zones[si].items.contains(QStringLiteral("pill"))) {
                const int st = out->zones[si].items.indexOf(QStringLiteral("status"));
                if (st >= 0) out->zones[si].items.insert(st + 1, QStringLiteral("pill"));
                else out->zones[si].items << QStringLiteral("pill");
            }
            out->pillMigrated = true;
        }
    }
    const QString style = o.value(QStringLiteral("zoneStyle")).toString();
    if (DockZones::validStyle(style)) out->zoneStyle = style;
    if (o.value(QStringLiteral("pinned")).isArray()) {
        out->pinnedSet = true;
        for (const QJsonValue &v : o.value(QStringLiteral("pinned")).toArray()) {
            const QString id = v.toString();
            if (!id.isEmpty() && !out->pinned.contains(id)) out->pinned << id;
        }
    }
    if (o.value(QStringLiteral("hiddenMetrics")).isArray()) {
        static const QStringList kValidMetrics = {
            QStringLiteral("agents"), QStringLiteral("cpu"), QStringLiteral("memory"),
            QStringLiteral("limits"), QStringLiteral("disk")};
        for (const QJsonValue &v : o.value(QStringLiteral("hiddenMetrics")).toArray()) {
            const QString id = v.toString();
            if (kValidMetrics.contains(id) && !out->hiddenMetrics.contains(id)) out->hiddenMetrics << id;
        }
    }
    return true;
}

bool write(const QString &path, const DockConfig &c, QString *error) {
    QDir().mkpath(QFileInfo(path).absolutePath());
    QJsonObject o;
    o[QStringLiteral("position")] = c.position;
    o[QStringLiteral("attached")] = c.attached;
    o[QStringLiteral("autohide")] = c.autohide;
    o[QStringLiteral("size")] = c.size;
    o[QStringLiteral("magnify")] = c.magnify;
    o[QStringLiteral("hideInTiling")] = c.hideInTiling;
    if (c.pinnedSet) o[QStringLiteral("pinned")] = QJsonArray::fromStringList(c.pinned);
    o[QStringLiteral("outputs")] = c.outputs;
    if (c.gap >= 0) o[QStringLiteral("gap")] = c.gap;
    if (c.zonesSet) {
        o[QStringLiteral("zones")] = DockZones::toJson(c.zones);
        o[QStringLiteral("statusMigrated")] = true;
        o[QStringLiteral("appsFirstMigrated")] = true;
        o[QStringLiteral("pillMigrated")] = true;
    }
    if (c.zoneStyle != QLatin1String("theme")) o[QStringLiteral("zoneStyle")] = c.zoneStyle;
    if (!c.hiddenMetrics.isEmpty()) o[QStringLiteral("hiddenMetrics")] = QJsonArray::fromStringList(c.hiddenMetrics);
    QSaveFile f(path);   // temp file next to the target, renamed over it on commit
    if (!f.open(QIODevice::WriteOnly)) { if (error) *error = f.errorString(); return false; }
    f.write(QJsonDocument(o).toJson(QJsonDocument::Indented));
    if (!f.commit()) { if (error) *error = f.errorString(); return false; }
    return true;
}

bool setKey(DockConfig *c, const QString &key, const QString &value, QString *error) {
    auto fail = [&](const QString &m) { if (error) *error = m; return false; };
    bool b = false;
    if (key == QLatin1String("position")) {
        if (!validPosition(value)) return fail(QStringLiteral("position must be bottom, left or right"));
        c->position = value;
    } else if (key == QLatin1String("size")) {
        if (!validSize(value)) return fail(QStringLiteral("size must be small, medium or large"));
        c->size = value;
    } else if (key == QLatin1String("outputs")) {
        if (!validOutputs(value)) return fail(QStringLiteral("outputs must be primary or all"));
        c->outputs = value;
    } else if (key == QLatin1String("attached") || key == QLatin1String("autohide") || key == QLatin1String("magnify") || key == QLatin1String("hideInTiling")) {
        if (!parseBool(value, &b)) return fail(key + QStringLiteral(" must be true or false"));
        if (key == QLatin1String("attached")) c->attached = b;
        else if (key == QLatin1String("autohide")) c->autohide = b;
        else if (key == QLatin1String("hideInTiling")) c->hideInTiling = b;
        else c->magnify = b;
    } else if (key == QLatin1String("gap")) {
        bool num = false;
        const int g = value.toInt(&num);
        if (value == QLatin1String("default")) c->gap = -1;
        else if (!num || g < 0 || g > 24) return fail(QStringLiteral("gap must be 0 to 24 (pixels) or default"));
        else c->gap = g;
    } else if (key == QLatin1String("zoneStyle")) {
        if (!DockZones::validStyle(value)) return fail(QStringLiteral("zoneStyle must be theme, pills, dividers or gaps"));
        c->zoneStyle = value;
    } else if (key == QLatin1String("zones")) {
        // the line `get zones` prints: every zone once, in order, a leading minus for a hidden one; items are kept
        const QStringList words = value.split(QLatin1Char(' '), Qt::SkipEmptyParts);
        QVector<DockZone> next;
        for (const QString &w : words) {
            const bool hidden = w.startsWith(QLatin1Char('-'));
            const QString id = hidden ? w.mid(1) : w;
            const int at = DockZones::indexOf(c->zones, id);
            if (at < 0 || DockZones::indexOf(next, id) >= 0) { next.clear(); break; }
            DockZone z = c->zones[at];
            z.show = !hidden;
            next << z;
        }
        if (next.size() != DockZones::zoneIds().size())
            return fail(QStringLiteral("zones must name system, pinned, open and custom once each, in order, "
                                       "a leading - to hide one (for example \"system pinned -open custom\")"));
        c->zones = next;
        c->zonesSet = true;
    } else {
        return fail(QStringLiteral("unknown key '%1' (position, attached, autohide, size, magnify, hideInTiling, outputs, gap, zoneStyle, "
                                   "zones; use pin/unpin for the pinned list and `zone` for the zones' items)").arg(key));
    }
    return true;
}

QString getKey(const DockConfig &c, const QString &key, bool *ok) {
    if (ok) *ok = true;
    if (key == QLatin1String("position")) return c.position;
    if (key == QLatin1String("size")) return c.size;
    if (key == QLatin1String("outputs")) return c.outputs;
    if (key == QLatin1String("attached")) return c.attached ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("autohide")) return c.autohide ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("hideInTiling")) return c.hideInTiling ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("magnify")) return c.magnify ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("pinned")) return c.pinned.join(QLatin1Char(' '));
    if (key == QLatin1String("gap")) return c.gap < 0 ? QStringLiteral("default") : QString::number(c.gap);
    if (key == QLatin1String("zoneStyle")) return c.zoneStyle;
    if (key == QLatin1String("zones")) return DockZones::summary(c.zones);
    if (ok) *ok = false;
    return {};
}

}  // namespace DockConfigFile

DockSettings::DockSettings(const QString &path, bool watch, QObject *parent)
    : QObject(parent), m_path(path.isEmpty() ? DockConfigFile::userPath() : path), m_watching(watch) {
    DockConfigFile::read(m_path, &m_c);
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(50);
    connect(&m_debounce, &QTimer::timeout, this, &DockSettings::reload);
    if (watch) {
        connect(&m_watch, &QFileSystemWatcher::fileChanged, this, [this] { m_debounce.start(); });
        connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { m_debounce.start(); });
        rewatch();
    }
}

void DockSettings::rewatch() {
    if (!m_watching) return;
    const QString dir = QFileInfo(m_path).absolutePath();
    QDir().mkpath(dir);
    if (!m_watch.directories().contains(dir)) m_watch.addPath(dir);
    if (QFileInfo::exists(m_path) && !m_watch.files().contains(m_path)) m_watch.addPath(m_path);
}

void DockSettings::reload() {
    DockConfig c;
    DockConfigFile::read(m_path, &c);   // a missing or broken file means the defaults
    rewatch();
    if (c == m_c) return;
    const bool pinChanged = c.pinned != m_c.pinned || c.pinnedSet != m_c.pinnedSet;
    const bool other = [&] { DockConfig a = c, b = m_c; a.pinned = b.pinned = {}; a.pinnedSet = b.pinnedSet; return a != b; }();
    m_c = c;
    if (other) emit changed();
    if (pinChanged) emit pinnedChanged();
}

bool DockSettings::commit(const DockConfig &c) {
    m_err.clear();
    if (!DockConfigFile::write(m_path, c, &m_err)) return false;
    rewatch();
    const DockConfig old = m_c;
    m_c = c;
    const bool pinChanged = c.pinned != old.pinned || c.pinnedSet != old.pinnedSet;
    DockConfig a = c, b = old;
    a.pinned = b.pinned = {};
    a.pinnedSet = b.pinnedSet = false;
    if (a != b) emit changed();
    if (pinChanged) emit pinnedChanged();
    return true;
}

bool DockSettings::set(const QString &key, const QString &value) {
    DockConfig c = m_c;
    m_err.clear();
    if (!DockConfigFile::setKey(&c, key, value, &m_err)) return false;
    return commit(c);
}

bool DockSettings::setPinned(const QStringList &ids) {
    DockConfig c = m_c;
    c.pinned = ids;
    c.pinnedSet = true;
    return commit(c);
}

QVariantMap DockSettings::zonesShown() const {
    QVariantMap m;
    for (const DockZone &z : m_c.zones) m[z.id] = z.show;
    return m;
}

QVariantMap DockSettings::metricsShown() const {
    QVariantMap m;
    for (const QString &id : {QStringLiteral("agents"), QStringLiteral("cpu"), QStringLiteral("memory"),
                              QStringLiteral("limits"), QStringLiteral("disk")})
        m[id] = !m_c.hiddenMetrics.contains(id);
    return m;
}

bool DockSettings::setMetricShown(const QString &id, bool show) {
    static const QStringList kValid = {QStringLiteral("agents"), QStringLiteral("cpu"), QStringLiteral("memory"),
                                       QStringLiteral("limits"), QStringLiteral("disk")};
    if (!kValid.contains(id)) return false;
    DockConfig c = m_c;
    if (show) c.hiddenMetrics.removeAll(id);
    else if (!c.hiddenMetrics.contains(id)) c.hiddenMetrics << id;
    return commit(c);
}

bool DockSettings::setZoneShown(const QString &zone, bool show) {
    DockConfig c = m_c;
    m_err.clear();
    if (!DockZones::setShown(&c.zones, zone, show, &m_err)) return false;
    c.zonesSet = true;
    return commit(c);
}
