// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS edge rule: an edge a person drags to resize a window stops where the usable area of its screen ends, so the
// dock keeps the same gap as beside new, maximised and tiled windows. KWin script, loaded by taos-kwin-bridge in the
// desktop session only.
//
// The area is KWin's own for a maximised window: the dock's reserved strip, gap included, is already in it. Nothing
// here has a number for the gap, and an edge with no dock or bar beyond it is left alone.
//
// Why KWin needs telling: a resize only snaps to the area within a few pixels, and goes on past it. It is brought
// back when the button is released. An edge that was already past the area when the drag began (the window was
// moved behind the dock) is the person's and stays.
var TOLERANCE = 1;   // logical pixels: fractional scales give fractional frames

function copy(r) {
    return { x: r.x, y: r.y, width: r.width, height: r.height };
}

// The frame a finished resize should have: from `start` (before the drag) and `end` (where it was let go).
function stopped(start, end, area, screen) {
    var left = end.x, top = end.y, right = end.x + end.width, bottom = end.y + end.height;
    var areaRight = area.x + area.width, areaBottom = area.y + area.height;
    if (area.x > screen.x && start.x >= area.x - TOLERANCE && left < area.x - TOLERANCE) left = area.x;
    if (area.y > screen.y && start.y >= area.y - TOLERANCE && top < area.y - TOLERANCE) top = area.y;
    if (areaRight < screen.x + screen.width && start.x + start.width <= areaRight + TOLERANCE
            && right > areaRight + TOLERANCE) right = areaRight;
    if (areaBottom < screen.y + screen.height && start.y + start.height <= areaBottom + TOLERANCE
            && bottom > areaBottom + TOLERANCE) bottom = areaBottom;
    return { x: left, y: top, width: right - left, height: bottom - top };
}

function watch(w) {
    if (!w || !(w.normalWindow || w.dialog)) return;
    var start = null, end = null;
    w.interactiveMoveResizeStarted.connect(function () {
        start = w.tile ? null : copy(w.frameGeometry);   // a tiled window's edges move the tiles
        end = null;
    });
    w.interactiveMoveResizeStepped.connect(function (geometry) {
        if (w.resize) end = copy(geometry);
    });
    w.interactiveMoveResizeFinished.connect(function () {
        if (!start || !end) return;                      // a move, or nothing happened
        var t = stopped(start, end, workspace.clientArea(KWin.MaximizeArea, w), w.output.geometry);
        if (t.x !== end.x || t.y !== end.y || t.width !== end.width || t.height !== end.height) w.frameGeometry = t;
        start = end = null;
    });
}

workspace.windowList().forEach(watch);
workspace.windowAdded.connect(watch);
print("taos-window-edges: loaded");
