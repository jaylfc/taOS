// SPDX-License-Identifier: AGPL-3.0-or-later
#include "layout.h"

#include <algorithm>
#include <cmath>

#include <QtGlobal>

#include "dockvalues.h"

namespace DockLayout {

int iconFor(const QString &size) {
    const int px = DockValues::sizePx(size);
    return px < 0 ? DockValues::kDefaultSize : px;
}

QSize fitSize(const QVector<QSize> &screens) {
    QSize s;
    for (const QSize &o : screens) s = s.isValid() ? s.boundedTo(o) : o;
    return s;
}

int resolveGap(int configured) {
    if (configured >= 0) return configured;
    bool ok = false;
    const int env = qEnvironmentVariableIntValue("TAOS_DOCK_GAP", &ok);
    return ok && env >= 0 && env <= 24 ? env : 14;
}

// Lays the zones along the strip. Pills: each zone its own segment (padding inside, a gap between). Dividers and gaps:
// one strip with the strip's padding at the ends and a slot between zones (a hairline in the middle for dividers).
// Cells: like gaps, with the cells' own slot size and a narrower gap.
static int layoutZones(const LayoutInput &in, Layout &l, int maxMain) {
    const bool pills = in.zoneStyle == QLatin1String("pills");
    const bool cells = in.zoneStyle == QLatin1String("cells");
    const int unit = cells ? Layout::cellsSlot : l.cell;
    // gaps and paddings grow and shrink with the icons (28 px is the drawing they are taken from)
    const double k = l.iconSize / 28.0;
    const auto scaled = [k](int px) { return int(std::lround(px * k)); };
    const int between = pills ? scaled(Layout::pillGap) : cells ? Layout::cellsZoneGap : scaled(Layout::zoneSlot);
    const int inner = pills ? scaled(Layout::pillPadding) : 0;
    // above 28 px a long row gives up icon size before the card is so narrow that a short title is cut off
    const int minPill = scaled(k > 1 ? 185 : 150);
    const int itemGap = pills ? int(std::lround(l.iconSize * double(Layout::pillItemGap) / 28.0)) : 0;

    // A round island (one item, pills only): as long as the strip is thick, its slot the whole circle.
    const auto round = [&](int z) { return pills && z == in.roundZoneIndex && in.zones[z].size() == 1; };

    // Pre-compute non-pill width so the pill can be clamped to fit on screen and never push the row off screen.
    int pillOuter = 0;
    if (!l.vertical && in.pillZoneIndex >= 0 && in.pillZoneIndex < in.zones.size()) {
        int other = pills ? 0 : 2 * l.padding;
        if (in.zones.size() > 1) other += (in.zones.size() - 1) * between;
        for (int z = 0; z < in.zones.size(); ++z) {
            if (z == in.pillZoneIndex) continue;
            if (round(z)) { other += l.stripCross; continue; }
            other += 2 * inner;
            for (int i = 0; i < in.zones[z].size(); ++i) {
                if (i > 0) other += itemGap;
                other += in.zones[z][i] * unit / 2;
            }
        }
        const int maxPill = std::max(minPill, maxMain - other);
        pillOuter = std::clamp(in.pillWidthPx, minPill, maxPill);
    }

    int pos = pills ? 0 : l.padding;
    for (int z = 0; z < in.zones.size(); ++z) {
        if (z > 0) {
            if (in.zoneStyle == QLatin1String("dividers")) l.dividers << pos + between / 2;
            pos += between;
        }
        const int start = pos;
        const int pad = round(z) ? 0 : inner;
        pos += pad;
        if (round(z)) {
            l.itemSlots << QPoint(pos, l.stripCross);
            pos += l.stripCross;
        } else if (!l.vertical && z == in.pillZoneIndex && in.zones[z].size() == 1) {
            const int len = std::max(0, pillOuter - 2 * inner);
            l.itemSlots << QPoint(pos, len);
            pos += len;
        } else {
            for (int i = 0; i < in.zones[z].size(); ++i) {
                if (i > 0) pos += itemGap;
                const int half = in.zones[z][i];
                // a wide item (half > 2) only along a horizontal strip; on a side dock every item is one cell tall
                const int len = l.vertical ? unit : half * unit / 2;
                l.itemSlots << QPoint(pos, len);
                pos += len;
            }
        }
        pos += pad;
        QRect zr = l.vertical ? QRect(0, start, l.stripCross, pos - start) : QRect(start, 0, pos - start, l.stripCross);
        if (!l.vertical && z == in.pillZoneIndex && l.pillExtraCross > 0) {
            zr.setTop(zr.top() - l.pillExtraCross);
        }
        if (z == in.pillZoneIndex) l.pillRect = zr;
        l.zoneRects << zr;
    }
    if (!pills) pos += l.padding;
    return pos;
}

Layout compute(const LayoutInput &in) {
    Layout l;
    l.vertical = in.position == QLatin1String("left") || in.position == QLatin1String("right");
    l.gap = in.attached ? 0 : in.gap;
    l.pillZoneIndex = in.pillZoneIndex;
    l.pillExtraCross = (!l.vertical && in.pillZoneIndex >= 0) ? std::max(0, in.pillExtraCross) : 0;
    const bool cells = in.zoneStyle == QLatin1String("cells");
    const bool floatingGlass = !in.attached && !cells;
    const int outerShadow = floatingGlass ? std::min(l.gap, 14) : 0;
    const int hoverRoom = floatingGlass ? 16 : 0;
    const int sideShadow = floatingGlass ? 20 : 0;
    l.margin = l.gap - outerShadow;
    const int mainAvail = (l.vertical ? in.output.height() : in.output.width()) - 16;
    // Too many items for the screen: the icons shrink until the dock fits, as on a Mac (never below kMinIcon; past
    // that the strip is clipped). Cells mode has a fixed cell, so only the clip applies there.
    for (int icon = iconFor(in.size);; icon -= 2) {
        l.iconSize = icon;
        l.radius = int(std::lround(l.iconSize * 20.0 / 28.0));
        l.stripCross = l.radius * 2;
        l.cell = int(std::lround(l.iconSize * 32.0 / 28.0));
        l.padding = int(std::lround(14 * l.iconSize / 28.0));
        const int level = in.magnify ? in.magnifyLevel : 0;
        l.headroom = int(std::lround(l.iconSize * level / 100.0));
        l.edge = std::max({l.iconSize * level / 110, sideShadow, in.minBand / 2});   // half an icon at the level `true` means; minBand: room for the minus at the ends
        const int pillHead = l.pillExtraCross > 0 ? l.pillExtraCross + 12 : 0;
        l.band = std::max({l.headroom, hoverRoom, pillHead, in.minBand});
        l.zoneRects.clear(); l.itemSlots.clear(); l.dividers.clear(); l.pillRect = QRect();
        l.stripMain = in.zones.isEmpty()
            ? 2 * l.padding + in.items * l.cell + in.separators * l.separatorWidth
            : layoutZones(in, l, mainAvail - 2 * l.edge);
        if (l.stripMain <= mainAvail - 2 * l.edge || icon - 2 < kMinIcon || cells) break;
    }
    l.stripMain = std::min(l.stripMain, std::max(l.cell + 2 * l.padding, mainAvail - 2 * l.edge));
    const int surfMain = l.stripMain + 2 * l.edge;
    const int surfCross = l.band + l.stripCross + outerShadow;
    l.surface = l.vertical ? QSize(surfCross, surfMain) : QSize(surfMain, surfCross);
    l.hiddenSurface = l.vertical ? QSize(kTriggerPx, surfMain) : QSize(surfMain, kTriggerPx);

    const QString pos = in.position;
    l.anchorBottom = pos == QLatin1String("bottom");
    l.anchorLeft = pos == QLatin1String("left");
    l.anchorRight = pos == QLatin1String("right");
    // Anchored to one edge only: the compositor centres the surface along it.
    if (l.anchorBottom) l.strip = QRect(l.edge, l.band, l.stripMain, l.stripCross);
    else if (l.anchorLeft) l.strip = QRect(outerShadow, l.edge, l.stripCross, l.stripMain);
    else l.strip = QRect(l.band, l.edge, l.stripCross, l.stripMain);
    // The compositor adds the margin to a positive exclusive zone. Reserve the strip PLUS the gap on
    // both sides (stripCross + 2*gap total); since outerShadow absorbs part of the screen-edge gap
    // inside the surface, exclusiveZone = stripCross + 2*gap - margin so reserved() == stripCross + 2*gap.
    // Auto-hiding reserves nothing. Hover/magnification headroom is never reserved.
    l.exclusiveZone = in.autohide ? 0 : l.stripCross + 2 * l.gap - l.margin;
    return l;
}

}  // namespace DockLayout

QPoint Layout::surfacePos(const QSize &o) const {
    if (anchorLeft) return QPoint(margin, (o.height() - surface.height()) / 2);
    if (anchorRight) return QPoint(o.width() - surface.width() - margin, (o.height() - surface.height()) / 2);
    return QPoint((o.width() - surface.width()) / 2, o.height() - surface.height() - margin);
}

QSize Layout::physical(qreal scale) const {
    return QSize(int(std::ceil(surface.width() * scale)), int(std::ceil(surface.height() * scale)));
}

int Layout::physicalExclusive(qreal scale) const { return int(std::ceil(reserved() * scale)); }

QRect Layout::inputRect() const {
    if (anchorLeft) return QRect(0, strip.y(), strip.x() + strip.width(), strip.height());
    if (anchorRight) return QRect(strip.x(), strip.y(), surface.width() - strip.x(), strip.height());
    return QRect(strip.x(), strip.y(), strip.width(), surface.height() - strip.y());
}

QRegion Layout::inputRegion() const {
    QRegion reg(inputRect());
    if (!pillRect.isEmpty()) reg += QRegion(pillRect.translated(strip.topLeft()));
    return reg;
}
