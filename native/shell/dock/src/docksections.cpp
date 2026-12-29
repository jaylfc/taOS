// SPDX-License-Identifier: AGPL-3.0-or-later
#include "docksections.h"

#include <QFile>
#include <QObject>
#include <algorithm>

#include "dockconfig.h"

namespace DockSections {

static const QStringList kBefore = {QStringLiteral("agents"), QStringLiteral("cpu"), QStringLiteral("memory")};
static const QStringList kAfter = {QStringLiteral("limits"), QStringLiteral("disk")};
static const QString kApps = QStringLiteral("apps");

QStringList knownIds() {
    return QStringList{kApps} + kBefore + DockZones::systemItemIds().mid(1) + kAfter + DockZones::customItemIds();
}
bool isKnown(const QString &id) { return knownIds().contains(id); }
bool removable(const QString &id) { return isKnown(id) && id != kApps; }
bool isMetric(const QString &id) { return kBefore.contains(id) || kAfter.contains(id); }

QString label(const QString &id) {
    if (id == kApps) return QObject::tr("Apps");
    if (id == QLatin1String("agents")) return QObject::tr("Agents");
    if (id == QLatin1String("cpu")) return QObject::tr("Processor");
    if (id == QLatin1String("memory")) return QObject::tr("Memory");
    if (id == QLatin1String("limits")) return QObject::tr("AI limits");
    if (id == QLatin1String("disk")) return QObject::tr("Disk");
    if (id == QLatin1String("status")) return QObject::tr("Quick settings");
    if (id == QLatin1String("pill")) return QObject::tr("Live activity");
    if (id == QLatin1String("search")) return QObject::tr("Search");
    if (id == QLatin1String("overview")) return QObject::tr("Overview");
    if (id == QLatin1String("notifications")) return QObject::tr("Notifications");
    if (id == QLatin1String("downloads")) return QObject::tr("Downloads");
    if (id == QLatin1String("clock")) return QObject::tr("Clock");
    return {};
}

QString hint(const QString &id) {
    if (id == QLatin1String("agents")) return QObject::tr("Who is working");
    if (id == QLatin1String("cpu")) return QObject::tr("How busy it is");
    if (id == QLatin1String("memory")) return QObject::tr("How much is used");
    if (id == QLatin1String("limits")) return QObject::tr("What is left");
    if (id == QLatin1String("disk")) return QObject::tr("Free space");
    if (id == QLatin1String("status")) return QObject::tr("Network and sound");
    if (id == QLatin1String("pill")) return QObject::tr("Music, timers, asks");
    if (id == QLatin1String("search")) return QObject::tr("Find anything");
    if (id == QLatin1String("overview")) return QObject::tr("All your windows");
    if (id == QLatin1String("notifications")) return QObject::tr("How many wait");
    if (id == QLatin1String("downloads")) return QObject::tr("Newest files");
    if (id == QLatin1String("clock")) return QObject::tr("Time and date");
    return {};
}

static QString zoneOf(const QString &id) {
    if (id == kApps) return QStringLiteral("pinned");
    if (DockZones::customItemIds().contains(id)) return QStringLiteral("custom");
    return QStringLiteral("system");
}

static DockZone *zone(DockConfig *c, const QString &id) {
    const int i = DockZones::indexOf(c->zones, id);
    return i < 0 ? nullptr : &c->zones[i];
}

bool contains(const DockConfig &c, const QString &id) {
    if (id == kApps) return true;
    if (!isKnown(id)) return false;
    const int i = DockZones::indexOf(c.zones, zoneOf(id));
    if (i < 0 || !c.zones[i].show) return false;
    return isMetric(id) ? !c.hiddenMetrics.contains(id) : c.zones[i].items.contains(id);
}

// The order the zones give, as the dock has always drawn it: the measuring islands stand around the System items.
static QStringList zoneDerived(const DockConfig &c) {
    QStringList out;
    for (const DockZone &z : c.zones) {
        if (!z.show) continue;
        if (z.id == QLatin1String("pinned") || z.id == QLatin1String("open")) {
            if (!out.contains(kApps)) out << kApps;
            continue;
        }
        QStringList ids = z.items;
        ids.removeAll(kApps);   // the launcher is part of the apps section
        if (z.id == QLatin1String("system")) ids = kBefore + ids + kAfter;
        for (const QString &id : std::as_const(ids))
            if (contains(c, id)) out << id;
    }
    if (!out.contains(kApps)) out.prepend(kApps);
    return out;
}

// Puts every id of `from` that `into` lacks and `keep` accepts after its nearest predecessor in `from`.
template <typename Keep>
static QStringList merged(QStringList into, const QStringList &from, Keep keep) {
    for (int i = 0; i < from.size(); ++i) {
        if (into.contains(from[i]) || !keep(from[i])) continue;
        int at = 0;
        for (int j = i - 1; j >= 0; --j)
            if (into.contains(from[j])) { at = into.indexOf(from[j]) + 1; break; }
        into.insert(at, from[i]);
    }
    return into;
}

bool ordered(const DockConfig &c) { return std::any_of(c.sections.begin(), c.sections.end(), isKnown); }

QStringList order(const DockConfig &c) {
    const QStringList derived = zoneDerived(c);
    if (!ordered(c)) return derived;
    QStringList out;
    for (const QString &id : c.sections)
        if (contains(c, id) && !out.contains(id)) out << id;
    return merged(out, derived, [](const QString &) { return true; });
}

// The stored list: the sections in the dock in their new order, everything else (away, or unknown) where it stood.
static void store(DockConfig *c, const QStringList &present) {
    c->sections = merged(present, c->sections, [](const QString &) { return true; });
}

static bool fail(QString *error, const QString &m) { if (error) *error = m; return false; }

static bool check(const QString &id, QString *error) {
    if (isKnown(id)) return true;
    return fail(error, QStringLiteral("no section '%1' (%2)").arg(id, knownIds().join(QStringLiteral(", "))));
}

bool add(DockConfig *c, const QString &id, int pos, QString *error) {
    if (!check(id, error)) return false;
    if (contains(*c, id)) return fail(error, QStringLiteral("%1 is already in the dock").arg(id));
    const QStringList before = c->sections;
    QStringList present = order(*c);
    DockZone *z = zone(c, zoneOf(id));
    if (!z) return fail(error, QStringLiteral("no zone for %1").arg(id));
    if (!z->show) {   // a hidden zone comes back with this section only: the rest of it stays in the list to add
        z->items.clear();
        if (z->id == QLatin1String("system")) c->hiddenMetrics = merged(c->hiddenMetrics, kBefore + kAfter, [](const QString &) { return true; });
        z->show = true;
        c->zonesSet = true;
    }
    if (isMetric(id)) c->hiddenMetrics.removeAll(id);
    else { z->items << id; c->zonesSet = true; }
    if (pos < 0 && before.contains(id)) {
        c->sections = before;
        store(c, order(*c));
        return true;
    }
    present.insert(pos < 0 || pos > present.size() ? present.size() : pos, id);
    c->sections = before;
    c->sections.removeAll(id);
    store(c, present);
    return true;
}

bool remove(DockConfig *c, const QString &id, QString *error) {
    if (!check(id, error)) return false;
    if (!removable(id))
        return fail(error, QStringLiteral("the apps section holds the launcher and your pinned apps and cannot be removed"));
    if (!contains(*c, id)) return fail(error, QStringLiteral("%1 is not in the dock").arg(id));
    store(c, order(*c));   // its place is remembered for when it comes back
    if (isMetric(id)) c->hiddenMetrics << id;
    else { zone(c, zoneOf(id))->items.removeAll(id); c->zonesSet = true; }
    return true;
}

bool move(DockConfig *c, const QString &id, int pos, QString *error) {
    if (!check(id, error)) return false;
    QStringList present = order(*c);
    const int from = present.indexOf(id);
    if (from < 0) return fail(error, QStringLiteral("%1 is not in the dock").arg(id));
    if (pos < 0 || pos >= present.size()) return fail(error, QStringLiteral("a section position is 0 to %1").arg(present.size() - 1));
    present.move(from, pos);
    store(c, present);
    return true;
}

void followZones(DockConfig *c) {
    if (!ordered(*c)) return;
    QStringList present = order(*c);
    const auto rank = [c](const QString &id) {
        const int i = DockZones::indexOf(c->zones, zoneOf(id));
        return id == kApps ? std::min(i, DockZones::indexOf(c->zones, QStringLiteral("open"))) : i;
    };
    std::stable_sort(present.begin(), present.end(), [&](const QString &a, const QString &b) { return rank(a) < rank(b); });
    store(c, present);
}

void restore(DockConfig *c, const DockConfig &s) {
    c->position = s.position; c->attached = s.attached; c->autohide = s.autohide; c->size = s.size; c->magnify = s.magnify;
    c->hideInTiling = s.hideInTiling; c->outputs = s.outputs; c->zoneStyle = s.zoneStyle;
    c->zones = s.zones; c->zonesSet = s.zonesSet; c->hiddenMetrics = s.hiddenMetrics; c->sections = s.sections;
}

void reset(DockConfig *c) {
    DockConfig fresh;
    for (const QString &id : std::as_const(c->sections))
        if (!isKnown(id)) fresh.sections << id;
    restore(c, fresh);
}

static QString backup(const QString &path) { return path + QStringLiteral(".before-reset"); }

bool resetFile(DockConfig *c, const QString &path, QString *error) {
    if (!DockConfigFile::write(backup(path), *c, error)) return false;
    reset(c);
    return true;
}

bool canUndo(const QString &path) { return QFile::exists(backup(path)); }
void forgetUndo(const QString &path) { QFile::remove(backup(path)); }

bool undoFile(DockConfig *c, const QString &path, QString *error) {
    DockConfig saved;
    if (!canUndo(path)) return fail(error, QStringLiteral("there is no reset to undo"));
    if (!DockConfigFile::read(backup(path), &saved, error)) return false;
    restore(c, saved);
    return true;
}

}  // namespace DockSections
