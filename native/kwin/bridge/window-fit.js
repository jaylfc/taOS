// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS window rule: a new window fits the usable area of its screen (below the bar, above the dock and its gap).
// KWin script, loaded by taos-kwin-bridge in the desktop session only (never the phone session).
//
// Why the OS does this: KWin tells a window how much room there is (xdg_toplevel configure_bounds) and lets it
// choose. Chromium and Electron do not read that, so they open behind the dock.
//
// The rule holds from the moment a window appears until it has settled. No timer and no polling: the window's own
// signals end it. After that the window is the person's, to move anywhere (a resized edge: window-edges.js). It has settled when
//   - the person starts to move or resize it, or it goes full screen, maximised or tiled;
//   - it was shrunk or moved by this rule and now fits;
//   - its geometry changes and it fits (the first real size of a window that commits late);
//   - it stops being the active window.
var TOLERANCE = 1;   // logical pixels: fractional scales give fractional frames

// True for anything the rule must never move or resize. The taOS dock, bar, launcher, menus, desktop icons and the
// lock screen are layer surfaces: KWin shows those it does not know as normal windows, and !moveable is what keeps
// the rule off them.
function handsOff(w) {
    return w.deleted || !w.managed || !(w.normalWindow || w.dialog) || w.specialWindow || w.popupWindow
        || w.inputMethod || w.fullScreen || w.maximizeMode !== 0 || !!w.tile || !w.moveable
        || w.move || w.resize;
}

// One axis: cap the length at the area (but never under the window's minimum), then slide the window inside.
// A window that still cannot fit starts at the area's start, so its title bar stays reachable.
function fitAxis(pos, length, areaPos, areaLength, minLength) {
    if (length > areaLength + TOLERANCE) length = Math.min(length, Math.max(Math.floor(areaLength), minLength));
    if (pos + length > areaPos + areaLength + TOLERANCE) pos = Math.floor(areaPos + areaLength - length);
    if (pos < areaPos - TOLERANCE) pos = Math.ceil(areaPos);
    return [pos, length];
}

function fitted(w, area) {
    var f = w.frameGeometry, c = w.clientGeometry, min = w.minSize;
    var x = fitAxis(f.x, f.width, area.x, area.width, Math.ceil(min.width + f.width - c.width));
    var y = fitAxis(f.y, f.height, area.y, area.height, Math.ceil(min.height + f.height - c.height));
    return { x: x[0], y: y[0], width: x[1], height: y[1] };
}

function watch(w) {
    if (!w || !(w.normalWindow || w.dialog)) return;
    var asked = null;        // the frame this rule asked for, once it has asked
    var writing = false;     // setting the frame reports a change straight back
    var wasActive = w.active;
    var hooks = [];

    function release() {
        for (var i = 0; i < hooks.length; i++) hooks[i][0].disconnect(hooks[i][1]);
        hooks = [];
    }

    function check(changed) {
        if (writing) return;
        if (handsOff(w)) { release(); return; }
        var f = w.frameGeometry;
        if (f.width <= 0 || f.height <= 0) return;   // no real size yet
        // KWin's own area for a maximised window on this window's screen and desktop: struts, scale and an
        // auto-hidden dock are already in it.
        var area = workspace.clientArea(KWin.MaximizeArea, w);
        // A dialog that is smaller than the area stays where its app put it.
        if ((w.dialog || w.transient) && f.width <= area.width + TOLERANCE && f.height <= area.height + TOLERANCE) {
            release();
            return;
        }
        var t = fitted(w, area);
        if (t.x === f.x && t.y === f.y && t.width === f.width && t.height === f.height) {
            if (changed || asked) release();
            return;
        }
        // Ask for each size once. A commit of the old size may still arrive before the app reads the request,
        // and an app that refuses must not be asked for ever.
        if (asked && asked.width === t.width && asked.height === t.height) return;
        asked = t;
        writing = true;
        w.frameGeometry = t;
        writing = false;
    }

    function on(signal, slot) {
        signal.connect(slot);
        hooks.push([signal, slot]);
    }
    on(w.frameGeometryChanged, function () { check(true); });
    on(w.interactiveMoveResizeStarted, release);
    on(w.fullScreenChanged, release);
    on(w.maximizedChanged, release);
    on(w.tileChanged, release);
    on(w.closed, release);
    on(w.activeChanged, function () {
        if (w.active) wasActive = true;
        else if (wasActive) release();
    });
    check(false);
}

// Windows that are already open are the person's: only windows added from now on.
workspace.windowAdded.connect(watch);
print("taos-window-fit: loaded");
