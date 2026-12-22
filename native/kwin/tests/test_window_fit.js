// SPDX-License-Identifier: AGPL-3.0-or-later
// The window-fit rule (bridge/window-fit.js, the shipped file) against a stub of KWin's script API.
// The same rule against a real KWin is window-fit/test_window_fit_kwin.py.
//   node native/kwin/tests/test_window_fit.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SCRIPT = path.join(__dirname, "../bridge/window-fit.js");
const AREA = { x: 0, y: 40, width: 3840, height: 1094 };   // bar above, dock and its gap below

function signal() {
    const slots = [];
    return {
        connect: (f) => slots.push(f),
        disconnect: (f) => { const i = slots.indexOf(f); if (i >= 0) slots.splice(i, 1); },
        emit: (...a) => slots.slice().forEach((f) => f(...a)),
        slots,
    };
}

function load() {
    const workspace = { windowAdded: signal(), areas: [], clientArea(option, w) {
        this.areas.push(option);
        return w.output === "second" ? { x: 3840, y: 0, width: 1920, height: 1014 } : Object.assign({}, AREA);
    } };
    const code = fs.existsSync(SCRIPT) ? fs.readFileSync(SCRIPT, "utf8") : "";
    vm.runInNewContext(code, { workspace, KWin: { MaximizeArea: "maximise" }, print: () => {}, Math });
    return workspace;
}

// A window as KWin gives it to a script. Writing frameGeometry is recorded and, as on Wayland, the position
// applies at once while the size waits for the app (commit()).
function makeWindow(x, y, width, height, more) {
    let frame = { x, y, width, height };
    const w = Object.assign({
        normalWindow: true, dialog: false, transient: false, managed: true, deleted: false, specialWindow: false,
        popupWindow: false, inputMethod: false, fullScreen: false, maximizeMode: 0, tile: null,
        moveable: true, move: false, resize: false, active: true, output: "first", minSize: { width: 0, height: 0 },
        requests: [],
        frameGeometryChanged: signal(), interactiveMoveResizeStarted: signal(), fullScreenChanged: signal(),
        maximizedChanged: signal(), tileChanged: signal(), closed: signal(), activeChanged: signal(),
    }, more || {});
    Object.defineProperty(w, "frameGeometry", {
        get: () => Object.assign({}, frame),
        set: (g) => {
            w.requests.push(Object.assign({}, g));
            if (g.x !== frame.x || g.y !== frame.y) {
                frame = { x: g.x, y: g.y, width: frame.width, height: frame.height };
                w.frameGeometryChanged.emit();
            }
        },
    });
    Object.defineProperty(w, "clientGeometry", { get: () => ({ x: frame.x, y: frame.y + 30, width: frame.width, height: frame.height - 30 }) });
    // the app commits a size (and KWin may keep or move the position)
    w.commit = (cw, ch, nx, ny) => {
        frame = { x: nx === undefined ? frame.x : nx, y: ny === undefined ? frame.y : ny, width: cw, height: ch };
        w.frameGeometryChanged.emit();
    };
    w.answer = () => { const g = w.requests[w.requests.length - 1]; if (g) w.commit(g.width, g.height, g.x, g.y); };
    return w;
}

function add(ws, w) { ws.windowAdded.emit(w); return w; }
const frameIs = (w, x, y, width, height) => {
    const f = w.frameGeometry;
    const got = [f.x, f.y, f.width, f.height].join(",");
    if (got !== [x, y, width, height].join(",")) throw new Error("frame is " + got + ", want " + [x, y, width, height]);
};
const untouched = (w) => { if (w.requests.length) throw new Error("moved or resized: " + JSON.stringify(w.requests)); };
const released = (w) => {
    for (const k of Object.keys(w)) if (w[k] && w[k].slots && w[k].slots.length) throw new Error("still watching " + k);
};

const tests = {
    oversized_window_is_shrunk_above_the_dock(ws) {
        const w = add(ws, makeWindow(983, 40, 1873, 1138));
        w.answer();
        frameIs(w, 983, 40, 1873, 1094);
        released(w);
    },
    it_asks_kwins_maximise_area_for_that_window(ws) {
        add(ws, makeWindow(983, 40, 1873, 1138));
        if (ws.areas[0] !== "maximise") throw new Error("asked for " + ws.areas[0]);
    },
    wider_and_taller_than_the_area(ws) {
        const w = add(ws, makeWindow(-100, 0, 4000, 1200));
        w.answer();
        frameIs(w, 0, 40, 3840, 1094);
    },
    off_the_left_edge_is_moved_in_size_kept(ws) {
        const w = add(ws, makeWindow(-300, 100, 800, 600));
        frameIs(w, 0, 100, 800, 600);
    },
    hanging_below_is_moved_up_size_kept(ws) {
        const w = add(ws, makeWindow(100, 900, 800, 600));
        frameIs(w, 100, 534, 800, 600);
    },
    its_own_output(ws) {
        const w = add(ws, makeWindow(4000, 0, 1905, 1080, { output: "second" }));
        w.answer();
        frameIs(w, 3840 + 15, 0, 1905, 1014);
    },
    a_window_that_fits_is_left_alone(ws) {
        const w = add(ws, makeWindow(100, 100, 800, 600));
        untouched(w);
    },
    a_fractional_frame_inside_the_area_is_left_alone(ws) {
        const w = add(ws, makeWindow(99.5, 39.6, 800.4, 1094.8));
        untouched(w);
    },
    a_late_size_after_window_added(ws) {
        const w = add(ws, makeWindow(1520, 267, 800, 600));
        w.commit(3838, 1150);
        w.answer();
        frameIs(w, 2, 40, 3838, 1094);
        released(w);
    },
    no_real_size_yet_then_an_oversized_one(ws) {
        const w = add(ws, makeWindow(0, 0, 0, 0));
        untouched(w);
        w.commit(1873, 1138, 983, 40);
        w.answer();
        frameIs(w, 983, 40, 1873, 1094);
    },
    a_stale_commit_before_the_app_reads_the_request(ws) {
        const w = add(ws, makeWindow(983, 40, 1873, 1138));
        w.commit(1873, 1138);
        w.answer();
        frameIs(w, 983, 40, 1873, 1094);
        if (w.requests.length !== 1) throw new Error(w.requests.length + " requests");
    },
    an_app_that_refuses_is_asked_once_and_keeps_its_title_bar(ws) {
        const w = add(ws, makeWindow(983, 200, 1873, 1400));
        for (let i = 0; i < 5; i++) w.commit(1873, 1400);
        if (w.requests.length !== 1) throw new Error(w.requests.length + " requests");
        frameIs(w, 983, 40, 1873, 1400);
    },
    a_minimum_size_larger_than_the_area(ws) {
        // minSize is the client's: the frame is 30 taller with its title bar
        const w = add(ws, makeWindow(0, 100, 4000, 1300, { minSize: { width: 3900, height: 1200 } }));
        w.answer();
        frameIs(w, 0, 40, 3900, 1230);
    },
    free_after_the_fit(ws) {
        const w = add(ws, makeWindow(983, 40, 1873, 1138));
        w.answer();
        w.commit(1873, 1300, -500, 900);
        frameIs(w, -500, 900, 1873, 1300);
    },
    free_once_the_person_moves_it(ws) {
        const w = add(ws, makeWindow(100, 100, 800, 600));
        w.interactiveMoveResizeStarted.emit();
        w.commit(800, 600, -400, 900);
        untouched(w);
        released(w);
    },
    free_once_it_has_been_left(ws) {
        const w = add(ws, makeWindow(100, 100, 800, 600));
        w.active = false;
        w.activeChanged.emit();
        w.commit(5000, 2000);
        untouched(w);
    },
    opening_in_the_background_is_not_having_been_left(ws) {
        const w = add(ws, makeWindow(100, 100, 800, 600, { active: false }));
        w.activeChanged.emit();
        w.commit(5000, 2000);
        if (!w.requests.length) throw new Error("not fitted");
    },
    free_after_a_fitting_geometry_change(ws) {
        const w = add(ws, makeWindow(100, 100, 800, 600));
        w.commit(900, 700);
        w.commit(5000, 2000);
        untouched(w);
    },
    a_full_screen_window_that_leaves_full_screen_is_not_refitted(ws) {
        const w = add(ws, makeWindow(0, 0, 3840, 1200, { fullScreen: true }));
        w.fullScreen = false;
        w.fullScreenChanged.emit();
        w.commit(3840, 1200);
        untouched(w);
    },
    windows_open_before_the_script_are_not_touched(ws) {
        if (ws.windowAdded.slots.length !== 1) throw new Error("not watching new windows");
    },
    a_large_dialog_is_fitted(ws) {
        const w = add(ws, makeWindow(0, 0, 900, 1300, { normalWindow: false, dialog: true }));
        w.answer();
        frameIs(w, 0, 40, 900, 1094);
    },
    a_small_dialog_stays_where_its_app_put_it(ws) {
        untouched(add(ws, makeWindow(-50, 1000, 400, 300, { normalWindow: false, dialog: true })));
        untouched(add(ws, makeWindow(-50, 1000, 400, 300, { transient: true })));
    },
};

// Every kind of window that must never be touched, each oversized and off the screen.
const never = {
    full_screen: { fullScreen: true }, maximised: { maximizeMode: 3 }, half_maximised: { maximizeMode: 1 },
    tiled: { tile: {} }, popup: { popupWindow: true, normalWindow: false }, other_panel: { specialWindow: true, normalWindow: false },
    // what KWin gives for the taOS dock, bar and lock screen (layer surfaces): a normal window that cannot be moved
    taos_dock_or_bar: { moveable: false },
    desktop_or_notification: { normalWindow: false }, on_screen_keyboard: { inputMethod: true },
    override_redirect: { managed: false }, being_dragged: { move: true }, being_resized: { resize: true },
    not_moveable: { moveable: false },
};
for (const [name, more] of Object.entries(never)) {
    tests["never_" + name] = (ws) => untouched(add(ws, makeWindow(-10, -10, 5000, 3000, Object.assign({}, more))));
}
tests.never_without_the_script_being_there = () => {
    if (!fs.existsSync(SCRIPT)) throw new Error("bridge/window-fit.js is missing");
};

let failed = 0;
for (const [name, test] of Object.entries(tests)) {
    try {
        test(load());
        console.log("PASS: " + name);
    } catch (e) {
        failed++;
        console.log("FAIL: " + name + ": " + e.message);
    }
}
console.log(Object.keys(tests).length - failed + " passed, " + failed + " failed");
process.exit(failed ? 1 : 0);
