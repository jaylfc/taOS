// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockzones.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QObject>

namespace DockZones {

QStringList zoneIds() { return {QStringLiteral("pinned"), QStringLiteral("open"), QStringLiteral("system"), QStringLiteral("custom")}; }
QStringList systemItemIds() { return {QStringLiteral("apps"), QStringLiteral("search"), QStringLiteral("overview"), QStringLiteral("notifications"), QStringLiteral("pill"), QStringLiteral("status")}; }
QStringList customItemIds() { return {QStringLiteral("downloads"), QStringLiteral("clock")}; }

QStringList itemIdsOf(const QString &zone) {
    if (zone == QLatin1String("system")) return systemItemIds();
    if (zone == QLatin1String("custom")) return customItemIds();
    return {};
}

bool validZone(const QString &id) { return zoneIds().contains(id); }
bool validStyle(const QString &s) {
    return s == QLatin1String("theme") || s == QLatin1String("pills") || s == QLatin1String("dividers") || s == QLatin1String("gaps");
}

QString label(const QString &zone) {
    if (zone == QLatin1String("system")) return QObject::tr("System");
    if (zone == QLatin1String("pill")) return QObject::tr("Pill");
    if (zone == QLatin1String("apps")) return QObject::tr("Apps");
    if (zone == QLatin1String("pinned")) return QObject::tr("Pinned apps");
    if (zone == QLatin1String("open")) return QObject::tr("Open apps");
    if (zone == QLatin1String("custom")) return QObject::tr("Custom");
    return {};
}

static DockZone defaultZone(const QString &id) {
    DockZone z;
    z.id = id;
    if (id == QLatin1String("system")) z.items = {QStringLiteral("status"), QStringLiteral("pill")};
    else if (id == QLatin1String("custom")) z.items = {};
    return z;
}

QVector<DockZone> defaults() {
    QVector<DockZone> v;
    for (const QString &id : zoneIds()) v << defaultZone(id);
    return v;
}

int indexOf(const QVector<DockZone> &zones, const QString &id) {
    for (int i = 0; i < zones.size(); ++i) if (zones[i].id == id) return i;
    return -1;
}

QVector<DockZone> fromJson(const QJsonValue &v) {
    if (!v.isArray()) return defaults();
    QVector<DockZone> out;
    for (const QJsonValue &e : v.toArray()) {
        const QJsonObject o = e.toObject();
        const QString id = o.value(QStringLiteral("id")).toString();
        if (!validZone(id) || indexOf(out, id) >= 0) continue;     // unknown or a second copy: dropped
        DockZone z = defaultZone(id);
        z.show = o.value(QStringLiteral("show")).toBool(true);
        if (o.value(QStringLiteral("items")).isArray()) {
            const QStringList allowed = itemIdsOf(id);
            z.items.clear();
            for (const QJsonValue &it : o.value(QStringLiteral("items")).toArray()) {
                const QString item = it.toString();
                if (allowed.contains(item) && !z.items.contains(item)) z.items << item;
            }
        }
        out << z;
    }
    for (const QString &id : zoneIds())
        if (indexOf(out, id) < 0) out << defaultZone(id);           // a missing zone comes back with its defaults
    return out;
}

QJsonValue toJson(const QVector<DockZone> &zones) {
    QJsonArray a;
    for (const DockZone &z : zones) {
        QJsonObject o;
        o[QStringLiteral("id")] = z.id;
        o[QStringLiteral("show")] = z.show;
        if (!itemIdsOf(z.id).isEmpty()) o[QStringLiteral("items")] = QJsonArray::fromStringList(z.items);
        a << o;
    }
    return a;
}

QString summary(const QVector<DockZone> &zones) {
    QStringList l;
    for (const DockZone &z : zones) l << (z.show ? z.id : QLatin1Char('-') + z.id);
    return l.join(QLatin1Char(' '));
}

static bool fail(QString *error, const QString &m) { if (error) *error = m; return false; }
static int find(QVector<DockZone> *z, const QString &zone, QString *error) {
    const int i = indexOf(*z, zone);
    if (i < 0) fail(error, QStringLiteral("no zone '%1' (system, pinned, open, custom)").arg(zone));
    return i;
}

bool setShown(QVector<DockZone> *z, const QString &zone, bool show, QString *error) {
    const int i = find(z, zone, error);
    if (i < 0) return false;
    (*z)[i].show = show;
    return true;
}

bool move(QVector<DockZone> *z, const QString &zone, int index, QString *error) {
    const int i = find(z, zone, error);
    if (i < 0) return false;
    if (index < 0 || index >= z->size()) return fail(error, QStringLiteral("a zone position is 0 to %1").arg(z->size() - 1));
    z->move(i, index);
    return true;
}

bool addItem(QVector<DockZone> *z, const QString &zone, const QString &item, int index, QString *error) {
    const int i = find(z, zone, error);
    if (i < 0) return false;
    const QStringList allowed = itemIdsOf(zone);
    if (allowed.isEmpty())
        return fail(error, QStringLiteral("the %1 zone holds apps, not items: pin an app with `taos-dock pin <id>`").arg(zone));
    if (!allowed.contains(item))
        return fail(error, QStringLiteral("the %1 zone takes %2").arg(zone, allowed.join(QStringLiteral(", "))));
    QStringList &items = (*z)[i].items;
    if (items.contains(item)) return fail(error, QStringLiteral("%1 is already in the %2 zone").arg(item, zone));
    items.insert(index < 0 || index > items.size() ? items.size() : index, item);
    return true;
}

bool removeItem(QVector<DockZone> *z, const QString &zone, const QString &item, QString *error) {
    const int i = find(z, zone, error);
    if (i < 0) return false;
    if (!(*z)[i].items.removeOne(item)) return fail(error, QStringLiteral("%1 is not in the %2 zone").arg(item, zone));
    return true;
}

QString effectiveStyle(const QString &configured, const QString &themeStyle, bool cellsMode) {
    if (cellsMode) return QStringLiteral("gaps");
    if (configured != QLatin1String("theme") && validStyle(configured)) return configured;
    if (themeStyle == QLatin1String("dividers") || themeStyle == QLatin1String("gaps")) return themeStyle;
    return QStringLiteral("pills");
}

}  // namespace DockZones
