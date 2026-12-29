// SPDX-License-Identifier: AGPL-3.0-or-later
// `taos-dock zones` and `taos-dock zone ...`: the agent path to every zone edit the dock's menus make.
#include "dockcli.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include "dockconfig.h"
#include "docksections.h"

namespace DockCli {

bool isZoneCommand(const QString &w) { return w == QLatin1String("zones") || w == QLatin1String("zone"); }

int runZones(const QStringList &a, const QString &path, QString *out, QString *err) {
    DockConfig c;
    DockConfigFile::read(path, &c);   // missing file: defaults
    auto fail = [&](const QString &m) { *err += QStringLiteral("taos-dock: ") + m + QLatin1Char('\n'); return 1; };
    if (a.value(0) == QLatin1String("zones")) {
        if (a.value(1) == QLatin1String("--json")) {
            QJsonArray zones;
            for (const DockZone &z : std::as_const(c.zones)) {
                QJsonObject o{{QStringLiteral("id"), z.id}, {QStringLiteral("label"), DockZones::label(z.id)}, {QStringLiteral("show"), z.show}};
                if (!DockZones::itemIdsOf(z.id).isEmpty()) {
                    o[QStringLiteral("items")] = QJsonArray::fromStringList(z.items);
                    o[QStringLiteral("available")] = QJsonArray::fromStringList(DockZones::itemIdsOf(z.id));
                }
                zones << o;
            }
            *out += QString::fromUtf8(QJsonDocument(QJsonObject{{QStringLiteral("zones"), zones}, {QStringLiteral("zoneStyle"), c.zoneStyle}})
                                          .toJson(QJsonDocument::Compact)) + QLatin1Char('\n');
            return 0;
        }
        for (const DockZone &z : std::as_const(c.zones))
            *out += QStringLiteral("%1\t%2\t%3\n").arg(z.id, z.show ? QStringLiteral("on") : QStringLiteral("off"), z.items.join(QLatin1Char(' ')));
        return 0;
    }
    const QString verb = a.value(1), zone = a.value(2);
    QString e;
    bool ok = false;
    if ((verb == QLatin1String("show") || verb == QLatin1String("hide")) && a.size() == 3) {
        ok = DockZones::setShown(&c.zones, zone, verb == QLatin1String("show"), &e);
    } else if (verb == QLatin1String("move") && a.size() == 4) {
        bool num = false;
        const int to = a.at(3).toInt(&num);
        ok = num ? DockZones::move(&c.zones, zone, to, &e) : (e = QStringLiteral("a zone position is a number"), false);
        if (ok) DockSections::followZones(&c);
    } else if (verb == QLatin1String("add") && (a.size() == 4 || a.size() == 5)) {
        bool num = true;
        const int at = a.size() == 5 ? a.at(4).toInt(&num) : -1;
        ok = num ? DockZones::addItem(&c.zones, zone, a.at(3), at, &e) : (e = QStringLiteral("a position is a number"), false);
    } else if (verb == QLatin1String("remove") && a.size() == 4) {
        ok = DockZones::removeItem(&c.zones, zone, a.at(3), &e);
    } else {
        return fail(QStringLiteral("usage: taos-dock zone show|hide <zone> | move <zone> <position> | add <zone> <item> [position] | remove <zone> <item>"));
    }
    if (!ok) return fail(e);
    c.zonesSet = true;
    if (!DockConfigFile::write(path, c, &e)) return fail(QStringLiteral("cannot write %1: %2").arg(path, e));
    return 0;
}

}  // namespace DockCli
