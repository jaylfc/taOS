// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QMargins>
#include <QPoint>
#include <QRect>
#include <QRegion>
#include <QSize>
#include <QString>
#include <QVector>

// Where the dock goes and how much room it keeps clear. All numbers are logical pixels (what the
// layer-shell protocol uses); Layout::physical() gives device pixels for an output scale.
struct LayoutInput {
    QString position = QStringLiteral("bottom");   // bottom | left | right
    QString size = QStringLiteral("small");        // small | medium | large | pixels (dockvalues.h)
    bool attached = false;
    bool autohide = false;
    bool magnify = false;
    int magnifyLevel = 55;                         // percent an icon grows under the pointer, when `magnify`
    int items = 0;                                 // application and minimised slots
    int separators = 0;
    // The zones, in order, each a list of item lengths in half cells (2 = one cell, 3 = a cell and a half). When set,
    // `items` and `separators` are ignored and the strip is laid out zone by zone in `zoneStyle`.
    QVector<QVector<int>> zones;
    QString zoneStyle = QStringLiteral("pills");   // pills | dividers | gaps | cells (a theme's cells mode)
    int gap = 14;                                  // floating: px between the strip and the screen edge
    QSize output = QSize(1920, 1080);              // logical size of the output
    int pillZoneIndex = -1;                        // index into `zones` for the pill island (-1 if absent)
    int roundZoneIndex = -1;                       // pills: this one-item zone is a circle as long as the strip is thick
    int pillWidthPx = 150;                         // desired outer width of the pill island in horizontal mode (>= 150)
    int pillExtraCross = 0;                        // extra height above stripCross when pill is expanded (question)
    int minBand = 0;                               // transparent room beside the strip that is needed anyway
};

struct Layout {
    bool vertical = false;        // strip runs top to bottom (left and right docks)
    int iconSize = 28;
    int cell = 32;                // one item slot along the strip
    int separatorWidth = 14;
    int padding = 14;             // inside the strip, along it
    int gap = 14;                 // floating: distance between the strip and the screen edge; 0 when attached
    int radius = 20;              // strip corner radius (full capsule: half of stripCross; outer corners only when attached)
    int stripCross = 40;          // strip thickness (across)
    int stripMain = 0;            // strip length (along)
    int band = 0;                 // transparent room beside the strip: only magnification needs any (else the surface IS the strip)
    int headroom = 0;             // growth room for magnified icons (equals `band`)
    int edge = 0;                 // extra room at both ends of the strip for magnified end items
    QSize surface;                // the layer surface: the strip (plus magnification headroom)
    QSize hiddenSurface;          // the surface while auto-hidden: a thin line on the screen edge that catches the pointer
    QRect strip;                  // the strip inside the surface
    // Zones (only when LayoutInput::zones is set). All in strip coordinates, along the main axis.
    QVector<QRect> zoneRects;     // pills: each pill; dividers and gaps: the span of each zone's items
    QVector<QPoint> itemSlots;        // per item, in model order: (offset along the strip, length)
    QVector<int> dividers;        // dividers: the centre of each hairline between two zones
    int pillZoneIndex = -1;
    int pillExtraCross = 0;
    QRect pillRect;               // in strip coordinates; grows upward when pillExtraCross > 0
    static constexpr int pillPadding = 14;     // inside a pill, at both ends
    static constexpr int pillGap = 9;          // between two pills
    static constexpr int pillItemGap = 9;      // between items inside a pill at small (32 slot + 9 gap = 41 pitch)
    static constexpr int zoneSlot = 16;        // dividers and gaps: the room between two zones
    static constexpr int cellsZoneGap = 10;    // cells: zones split by a gap, no hairline
    static constexpr int cellsSlot = 52;       // cells: one cell along the strip
    int margin = 14;              // layer-shell margin on the anchored edge (gap minus outer shadow padding)
    bool anchorTop = false, anchorBottom = false, anchorLeft = false, anchorRight = false;
    int exclusiveZone = 0;        // 0 when auto-hiding; otherwise the strip plus the gap. The compositor adds the
                                  // anchored margin, so the reserved area clears the gap on BOTH sides of the dock:
                                  // windows keep the gap clear above (or beside) it, not just at the screen edge.
    int reserved() const { return exclusiveZone > 0 ? exclusiveZone + margin : 0; }
    // Surface position in the output's logical coordinates.
    QPoint surfacePos(const QSize &output) const;
    QSize physical(qreal scale) const;
    int physicalExclusive(qreal scale) const;
    // Offset that moves the strip fully off the screen along its cross axis (auto-hide slide).
    int slideDistance() const { return stripCross + gap + band + 2; }
    // Input region in surface coordinates: the strip plus the way down to the screen edge so edge clicks still hit an
    // icon, while transparent hover headroom and side shadow margins never steal clicks from the desktop or windows.
    // When the pill expands upward (question), inputRegion() adds only the pill rectangle instead of widening the whole row.
    QRect inputRect() const;
    QRegion inputRegion() const;
};

namespace DockLayout {
int iconFor(const QString &size);   // 28 / 36 / 48 or the number, unknown gives small
// The one screen the shared layout is made for: the narrowest and lowest of them, so the dock fits every one.
QSize fitSize(const QVector<QSize> &screens);
Layout compute(const LayoutInput &in);
// dock.json "gap" (0..24, -1 unset) wins; else the session default $TAOS_DOCK_GAP (the KWin session sets 14); else 14.
int resolveGap(int configured);
constexpr int kTriggerPx = 2;
constexpr int kMinIcon = 20;   // the smallest a dock icon gets when it shrinks to fit the screen
}
