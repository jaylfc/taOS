// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS tiling rule: windows stacked with KWin's quick tiling (drag to an edge or corner, Super+arrows) get equal
// heights. KWin script, loaded by taos-kwin-bridge in the desktop session only.
//
// KWin keeps ONE top/bottom split for each screen. A split dragged once stayed for every window tiled afterwards,
// until the last tiled window had gone, and its halves are halves of the screen, not of the space between the bar
// and the dock. So each time a window enters or leaves a top or bottom tile, the split goes back to equal halves of
// the usable area, moved only as far as a window's minimum height needs. A split the person drags stays while the
// same windows are tiled. Custom tile layouts (Meta+T) are left alone. It only sets KWin's own split: no tiler.
var stacked = {};   // window id -> the window, while it sits in a top or bottom quick tile

// Quick tiles hang outside the custom layout's tree; a half or quarter height means it is stacked.
function isStacked(w) {
    var t = w.tile;
    if (!t || t.relativeGeometry.height > 0.99) return false;
    var root = workspace.tilingForScreen(w.output).rootTile;
    for (var p = t; p; p = p.parent) if (p === root) return false;
    return true;
}

function minimumHeight(w) {
    return Math.ceil(w.minSize.height + w.frameGeometry.height - w.clientGeometry.height);
}

function level(output) {
    var tile = null, needTop = 0, needBottom = 0, area = null;
    Object.keys(stacked).forEach(function (id) {
        var w = stacked[id];
        if (w.deleted || w.output !== output || !w.tile) return;
        var top = w.tile.relativeGeometry.y < 0.01;
        if (top) needTop = Math.max(needTop, minimumHeight(w));
        else needBottom = Math.max(needBottom, minimumHeight(w));
        tile = w.tile;
        area = workspace.clientArea(KWin.MaximizeArea, w);
    });
    if (!tile) return;   // nothing stacked: KWin resets its split by itself
    var height = area.height / 2;
    if (needTop + needBottom <= area.height) height = Math.min(Math.max(height, needTop), area.height - needBottom);
    var split = (area.y + height - output.geometry.y) / output.geometry.height;
    var g = tile.relativeGeometry;
    tile.relativeGeometry = g.y < 0.01 ? { x: g.x, y: 0, width: g.width, height: split }
        : { x: g.x, y: split, width: g.width, height: 1 - split };
}

function watch(w) {
    if (!w || !(w.normalWindow || w.dialog)) return;
    var id = String(w.internalId);
    function changed() {
        var was = stacked[id] !== undefined, now = !w.deleted && isStacked(w);
        if (now) stacked[id] = w; else delete stacked[id];
        if (was || now) level(w.output);
    }
    w.tileChanged.connect(changed);
    w.closed.connect(function () {
        if (stacked[id] === undefined) return;
        delete stacked[id];
        level(w.output);
    });
    // Already tiled when the script loads (the bridge was restarted): remembered, and left as it is.
    if (isStacked(w)) stacked[id] = w;
}

workspace.windowList().forEach(watch);
workspace.windowAdded.connect(watch);
print("taos-window-tiles: loaded");
