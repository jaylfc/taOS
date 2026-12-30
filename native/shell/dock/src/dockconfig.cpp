// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockconfig.h"

#include "dockfile.h"
#include "docksections.h"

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
bool validSize(const QString &v) { return DockValues::sizePx(v) >= 0; }
bool validOutputs(const QString &v) { return v == QLatin1String("primary") || v == QLatin1String("all"); }

bool parseBool(const QString &v, bool *out) {
    const QString s = v.trimmed().toLower();
    if (s == QLatin1String("true") || s == QLatin1String("on") || s == QLatin1String("yes") || s == QLatin1String("1")) { *out = true; return true; }
    if (s == QLatin1String("false") || s == QLatin1String("off") || s == QLatin1String("no") || s == QLatin1String("0")) { *out = false; return true; }
    return false;
}

static bool validLimitsStyle(const QString &v) {
    return v == QLatin1String("rings") || v == QLatin1String("numbers") || v == QLatin1String("names");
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
    out->minimiseIntoIcon = o.value(QStringLiteral("minimiseIntoIcon")).toBool(false);
    out->size = DockValues::sizeToken(o.value(QStringLiteral("size")));
    out->magnify = DockValues::magnifyToken(o.value(QStringLiteral("magnify")));
    out->hideInTiling = o.value(QStringLiteral("hideInTiling")).toBool(true);
    // Window previews: anything missing or broken means on, after the usual delay.
    out->previews = o.value(QStringLiteral("previews")).toBool(true);
    out->previewPictures = o.value(QStringLiteral("previewPictures")).toBool(true);
    const QJsonValue delay = o.value(QStringLiteral("previewDelay"));
    if (delay.isDouble() && delay.toDouble() >= 0 && delay.toDouble() <= 2000) out->previewDelay = delay.toInt(450);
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
    const QString limits = o.value(QStringLiteral("limitsStyle")).toString();
    if (validLimitsStyle(limits)) out->limitsStyle = limits;
    if (o.value(QStringLiteral("pinned")).isArray()) {
        out->pinnedSet = true;
        for (const QJsonValue &v : o.value(QStringLiteral("pinned")).toArray()) {
            const QString id = v.toString();
            if (!id.isEmpty() && !out->pinned.contains(id)) out->pinned << id;
        }
    }
    for (const QJsonValue &v : o.value(QStringLiteral("sections")).toArray()) {
        const QString id = v.toString();   // unknown ids are a newer version's: kept
        if (!id.isEmpty() && !out->sections.contains(id)) out->sections << id;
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
    o[QStringLiteral("minimiseIntoIcon")] = c.minimiseIntoIcon;
    o[QStringLiteral("size")] = DockValues::sizeJson(c.size);
    o[QStringLiteral("magnify")] = DockValues::magnifyJson(c.magnify);
    o[QStringLiteral("hideInTiling")] = c.hideInTiling;
    o[QStringLiteral("previews")] = c.previews;
    o[QStringLiteral("previewPictures")] = c.previewPictures;
    o[QStringLiteral("previewDelay")] = c.previewDelay;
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
    if (c.limitsStyle != QLatin1String("rings")) o[QStringLiteral("limitsStyle")] = c.limitsStyle;
    if (!c.hiddenMetrics.isEmpty()) o[QStringLiteral("hiddenMetrics")] = QJsonArray::fromStringList(c.hiddenMetrics);
    if (!c.sections.isEmpty()) o[QStringLiteral("sections")] = QJsonArray::fromStringList(c.sections);
    DockFile::keepUnknown(path, &o);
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
        if (!validSize(value)) return fail(QStringLiteral("size must be small, medium, large or 20 to 64 (pixels)"));
        c->size = value;
    } else if (key == QLatin1String("outputs")) {
        if (!validOutputs(value)) return fail(QStringLiteral("outputs must be primary or all"));
        c->outputs = value;
    } else if (key == QLatin1String("magnify")) {
        int level = 0;
        if (DockValues::isWholeNumber(value, &level)) {
            if (level < 0 || level > DockValues::kMaxMagnify) return fail(QStringLiteral("magnify must be true, false or 0 to 100"));
            c->magnify = QString::number(level);
        } else {
            if (!parseBool(value, &b)) return fail(QStringLiteral("magnify must be true, false or 0 to 100"));
            c->magnify = b ? QStringLiteral("true") : QStringLiteral("false");
        }
    } else if (key == QLatin1String("attached") || key == QLatin1String("autohide") || key == QLatin1String("minimiseIntoIcon") || key == QLatin1String("hideInTiling")) {
        if (!parseBool(value, &b)) return fail(key + QStringLiteral(" must be true or false"));
        if (key == QLatin1String("attached")) c->attached = b;
        else if (key == QLatin1String("autohide")) c->autohide = b;
        else if (key == QLatin1String("minimiseIntoIcon")) c->minimiseIntoIcon = b;
        else c->hideInTiling = b;
    } else if (key == QLatin1String("previews")) {
        if (!parseBool(value, &b)) return fail(QStringLiteral("previews must be true or false"));
        c->previews = b;
    } else if (key == QLatin1String("previewPictures")) {
        if (!parseBool(value, &b)) return fail(QStringLiteral("previewPictures must be true or false"));
        c->previewPictures = b;
    } else if (key == QLatin1String("previewDelay")) {
        bool num = false;
        const int ms = value.toInt(&num);
        if (!num || ms < 0 || ms > 2000) return fail(QStringLiteral("previewDelay must be 0 to 2000 (milliseconds)"));
        c->previewDelay = ms;
    } else if (key == QLatin1String("gap")) {
        bool num = false;
        const int g = value.toInt(&num);
        if (value == QLatin1String("default")) c->gap = -1;
        else if (!num || g < 0 || g > 24) return fail(QStringLiteral("gap must be 0 to 24 (pixels) or default"));
        else c->gap = g;
    } else if (key == QLatin1String("limitsStyle")) {
        if (!validLimitsStyle(value)) return fail(QStringLiteral("limitsStyle must be rings, numbers or names"));
        c->limitsStyle = value;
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
        const bool moved = DockZones::summary(next).remove(QLatin1Char('-')) != DockZones::summary(c->zones).remove(QLatin1Char('-'));
        c->zones = next;
        c->zonesSet = true;
        if (moved) DockSections::followZones(c);
    } else {
        return fail(QStringLiteral("unknown key '%1' (position, attached, autohide, size, magnify, hideInTiling, previews, previewDelay, outputs, gap, zoneStyle, limitsStyle, "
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
    if (key == QLatin1String("minimiseIntoIcon")) return c.minimiseIntoIcon ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("hideInTiling")) return c.hideInTiling ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("magnify")) return c.magnify;
    if (key == QLatin1String("previews")) return c.previews ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("previewPictures")) return c.previewPictures ? QStringLiteral("true") : QStringLiteral("false");
    if (key == QLatin1String("previewDelay")) return QString::number(c.previewDelay);
    if (key == QLatin1String("pinned")) return c.pinned.join(QLatin1Char(' '));
    if (key == QLatin1String("gap")) return c.gap < 0 ? QStringLiteral("default") : QString::number(c.gap);
    if (key == QLatin1String("zoneStyle")) return c.zoneStyle;
    if (key == QLatin1String("limitsStyle")) return c.limitsStyle;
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
    m_previewTimeout.setSingleShot(true);
    m_previewTimeout.setInterval(20000);   // whoever was dragging is gone: back to the file
    connect(&m_previewTimeout, &QTimer::timeout, this, &DockSettings::endPreview);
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

bool DockSettings::preview(const QString &key, int value) {
    if (key == QLatin1String("size") && value >= DockValues::kMinSize && value <= DockValues::kMaxSize) m_previewSize = value;
    else if (key == QLatin1String("magnify") && value >= 0 && value <= DockValues::kMaxMagnify) m_previewMagnify = value;
    else return false;
    m_previewTimeout.start();
    emit changed();
    return true;
}

void DockSettings::previewConfig(const DockConfig &c) {
    m_previewTimeout.start();
    if (c == m_c) return;
    m_c = c;
    emit changed();
}

void DockSettings::endPreview() {
    m_previewTimeout.stop();
    const bool was = m_previewSize >= 0 || m_previewMagnify >= 0;
    m_previewSize = m_previewMagnify = -1;
    reload();
    if (was) emit changed();
}

bool DockSettings::set(const QString &key, const QString &value) {
    DockConfig c = m_c;
    m_err.clear();
    if (!DockConfigFile::setKey(&c, key, value, &m_err)) return false;
    // A slider released where it stands, or on the number a word already means, writes nothing.
    bool same = false, previewed = false;
    if (key == QLatin1String("size")) {
        same = DockValues::sizePx(c.size) == DockValues::sizePx(m_c.size);
        previewed = m_previewSize >= 0;
        m_previewSize = -1;
    } else if (key == QLatin1String("magnify")) {
        same = DockValues::magnifyLevel(c.magnify) == DockValues::magnifyLevel(m_c.magnify);
        previewed = m_previewMagnify >= 0;
        m_previewMagnify = -1;
    }
    if (!same) {
        if (!commit(c)) return false;
    } else if (previewed) {
        emit changed();
    }
    return true;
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
