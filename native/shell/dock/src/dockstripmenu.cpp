// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockstripmenu.h"

#include <QObject>

namespace DockStripMenu {

static DockMenuRow row(const QString &id, const QString &text) { DockMenuRow r; r.id = id; r.text = text; return r; }
static DockMenuRow sep() { DockMenuRow r; r.kind = DockMenuRow::Separator; return r; }
static DockMenuRow choice(const QString &key, const QString &value, const QString &text, const QString &current, const QString &what) {
    DockMenuRow r = row(QStringLiteral("dock-set:%1:%2").arg(key, value), text);
    r.checkable = true;
    r.current = current == value;
    r.accessible = QStringLiteral("%1: %2").arg(what, text);
    return r;
}
static DockMenuRow toggle(const QString &key, bool on, const QString &text) {
    DockMenuRow r = row(QStringLiteral("dock-set:%1:%2").arg(key, on ? QStringLiteral("false") : QStringLiteral("true")), text);
    r.checkable = true;
    r.current = on;
    return r;
}
static QString styleName(const QString &s) {
    if (s == QLatin1String("dividers")) return QObject::tr("Dividers");
    if (s == QLatin1String("gaps")) return QObject::tr("Gaps");
    return QObject::tr("Pills");
}

QVector<DockMenuRow> rows(const DockConfig &c, const QString &effectiveStyle) {
    QVector<DockMenuRow> v;
    DockMenuRow zones = row(QStringLiteral("zones"), QObject::tr("Zones"));
    zones.accessible = QObject::tr("Zones: which parts of the dock show");
    for (const DockZone &z : c.zones) {
        DockMenuRow r = row(QStringLiteral("zone-toggle:") + z.id, DockZones::label(z.id));
        r.checkable = true;
        r.current = z.show;
        r.accessible = QObject::tr("Show the %1 zone").arg(DockZones::label(z.id));
        zones.children << r;
    }
    v << zones;
    DockMenuRow style = row(QStringLiteral("zone-style"), QObject::tr("Zone style"));
    const QString what = QObject::tr("Zone style");
    style.children << choice(QStringLiteral("zoneStyle"), QStringLiteral("theme"), QObject::tr("Theme default (%1)").arg(styleName(effectiveStyle)), c.zoneStyle, what);
    style.children << choice(QStringLiteral("zoneStyle"), QStringLiteral("pills"), QObject::tr("Pills"), c.zoneStyle, what);
    style.children << choice(QStringLiteral("zoneStyle"), QStringLiteral("dividers"), QObject::tr("Dividers"), c.zoneStyle, what);
    style.children << choice(QStringLiteral("zoneStyle"), QStringLiteral("gaps"), QObject::tr("Gaps"), c.zoneStyle, what);
    v << style;
    DockMenuRow pos = row(QStringLiteral("position"), QObject::tr("Position"));
    const QString p = QObject::tr("Position");
    pos.children << choice(QStringLiteral("position"), QStringLiteral("bottom"), QObject::tr("Bottom"), c.position, p)
                 << choice(QStringLiteral("position"), QStringLiteral("left"), QObject::tr("Left"), c.position, p)
                 << choice(QStringLiteral("position"), QStringLiteral("right"), QObject::tr("Right"), c.position, p);
    v << pos;
    DockMenuRow size = row(QStringLiteral("size"), QObject::tr("Size"));
    const QString s = QObject::tr("Size");
    // a word is ticked when the number in the file is its number
    const int px = DockValues::sizePx(c.size);
    const QString word = px == 28 ? QStringLiteral("small") : px == 36 ? QStringLiteral("medium") : px == 48 ? QStringLiteral("large") : c.size;
    size.children << choice(QStringLiteral("size"), QStringLiteral("small"), QObject::tr("Small"), word, s)
                  << choice(QStringLiteral("size"), QStringLiteral("medium"), QObject::tr("Medium"), word, s)
                  << choice(QStringLiteral("size"), QStringLiteral("large"), QObject::tr("Large"), word, s);
    v << size;
    v << toggle(QStringLiteral("magnify"), DockValues::magnifyLevel(c.magnify) > 0, QObject::tr("Magnify icons"));
    v << toggle(QStringLiteral("autohide"), c.autohide, QObject::tr("Hide automatically"));
    v << sep();
    v << row(QStringLiteral("overview"), QObject::tr("Overview"));
    v << row(QStringLiteral("settings"), QObject::tr("Customise the dock"));
    return v;
}

bool apply(const QString &id, DockConfig *c, QString *error) {
    if (id.startsWith(QLatin1String("zone-toggle:"))) {
        const QString zone = id.mid(12);
        const int i = DockZones::indexOf(c->zones, zone);
        if (i < 0) { if (error) *error = QStringLiteral("no zone '%1'").arg(zone); return false; }
        c->zones[i].show = !c->zones[i].show;
        c->zonesSet = true;
        return true;
    }
    if (id.startsWith(QLatin1String("dock-set:"))) {
        const QString rest = id.mid(9);
        const int colon = rest.indexOf(QLatin1Char(':'));
        if (colon < 0) { if (error) *error = QStringLiteral("bad row '%1'").arg(id); return false; }
        return DockConfigFile::setKey(c, rest.left(colon), rest.mid(colon + 1), error);
    }
    if (error) *error = QStringLiteral("not a dock option row: '%1'").arg(id);
    return false;
}

}  // namespace DockStripMenu
