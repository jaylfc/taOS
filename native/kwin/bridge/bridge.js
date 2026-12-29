// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS window bridge (KWin script, loaded once per session by taos-kwin-bridge).
// Pushes the window list to the bridge daemon over D-Bus on every change, and binds the
// taOS key shortcuts that run commands (the daemon owns the command table, the script only
// names the key).
var SVC = "org.taos.KWinBridge", PATH = "/org/taos/KWinBridge", IFACE = "org.taos.KWinBridge";
var lastMinimised = [];   // internal ids, most recent last

function listed(w) {
    return w && (w.normalWindow || w.dialog) && !w.skipTaskbar && !w.deleted;
}

function snapshot() {
    var out = [];
    var active = workspace.activeWindow;
    var wl = workspace.windowList();
    for (var i = 0; i < wl.length; i++) {
        var w = wl[i];
        if (!listed(w)) continue;
        var g = w.frameGeometry;
        var desks = [];
        if (w.desktops) for (var d = 0; d < w.desktops.length; d++) desks.push(w.desktops[d].name);
        out.push({
            uuid: String(w.internalId),
            app_id: String(w.desktopFileName || w.resourceClass || ""),
            res_class: String(w.resourceClass || ""),
            title: String(w.caption || ""),
            pid: w.pid || 0,
            desktops: desks,
            all_desktops: !!w.onAllDesktops,
            focused: active === w,
            minimised: !!w.minimized,
            fullscreen: !!w.fullScreen,
            maximised: w.maximizeMode === 3,
            output: w.output ? String(w.output.name) : "",
            x: Math.round(g.x), y: Math.round(g.y), width: Math.round(g.width), height: Math.round(g.height),
            dialog: !!w.dialog,
            attention: !!w.demandsAttention,
            no_capture: !!w.excludeFromCapture   // KWin versions without it: false
        });
    }
    var spaces = [];
    var cur = workspace.currentDesktop;
    var ds = workspace.desktops;
    for (var j = 0; j < ds.length; j++) spaces.push({ name: String(ds[j].name), id: String(ds[j].id), focused: ds[j] === cur });
    return JSON.stringify({ windows: out, spaces: spaces, last_minimised: lastMinimised.slice(-8) });
}

var pending = false;
var timer = new QTimer();
timer.singleShot = true;
timer.interval = 15;
timer.timeout.connect(function () {
    pending = false;
    callDBus(SVC, PATH, IFACE, "Update", snapshot());
});
function changed() { if (!pending) { pending = true; timer.start(); } }

function watch(w) {
    if (!w) return;
    var sigs = ["captionChanged", "minimizedChanged", "fullScreenChanged", "maximizedChanged", "outputChanged",
                "desktopsChanged", "skipTaskbarChanged", "desktopFileNameChanged", "activeChanged",
                "demandsAttentionChanged", "excludeFromCaptureChanged"];
    for (var i = 0; i < sigs.length; i++) if (w[sigs[i]]) w[sigs[i]].connect(changed);
    if (w.minimizedChanged) w.minimizedChanged.connect(function () {
        var id = String(w.internalId);
        lastMinimised = lastMinimised.filter(function (x) { return x !== id; });
        if (w.minimized) lastMinimised.push(id);
    });
}

var all = workspace.windowList();
for (var k = 0; k < all.length; k++) watch(all[k]);
workspace.windowAdded.connect(function (w) { watch(w); changed(); });
workspace.windowRemoved.connect(function (w) {
    var id = String(w.internalId);
    lastMinimised = lastMinimised.filter(function (x) { return x !== id; });
    changed();
});
workspace.windowActivated.connect(changed);
workspace.currentDesktopChanged.connect(changed);
workspace.desktopsChanged.connect(changed);
if (workspace.screensChanged) {
    var screensPending = false;
    var screensTimer = new QTimer();
    screensTimer.singleShot = true;
    screensTimer.interval = 120;
    screensTimer.timeout.connect(function () {
        screensPending = false;
        callDBus(SVC, PATH, IFACE, "ScreensChanged");
    });
    workspace.screensChanged.connect(function () {
        if (!screensPending) { screensPending = true; screensTimer.start(); }
    });
}

// Restore the window minimised last (Super+Shift+M on the sway session).
registerShortcut("taOS: restore last minimised", "taOS: restore last minimised", "Meta+Shift+M", function () {
    var wl = workspace.windowList();
    for (var i = lastMinimised.length - 1; i >= 0; i--) {
        for (var j = 0; j < wl.length; j++) {
            if (String(wl[j].internalId) === lastMinimised[i] && wl[j].minimized) {
                wl[j].minimized = false;
                workspace.activeWindow = wl[j];
                return;
            }
        }
    }
});

// Keys that run a taOS command. The daemon maps the name to a fixed argv; nothing here is a shell string.
var keys = [
    ["launcher", "taOS: launcher", "Meta+Space"],
    ["terminal", "taOS: terminal", "Meta+Return"],
    ["shortcuts-help", "taOS: keyboard shortcuts", "Meta+Ctrl+Shift+H"],
    ["display-wake", "taOS: wake displays", "Meta+Ctrl+Alt+G"],
    ["dock-focus", "taOS: focus the dock", "Meta+D"],
    ["screenshot", "taOS: screenshot", "Print"],
    ["screenshot-region", "taOS: screenshot of an area", "Shift+Print"],
    ["volume-up", "taOS: volume up", "Volume Up"],
    ["volume-down", "taOS: volume down", "Volume Down"],
    ["volume-mute", "taOS: mute", "Volume Mute"],
    ["mic-mute", "taOS: microphone mute", "Microphone Mute"],
    ["lock", "taOS: lock screen", "Meta+L"],
    ["sign-out", "taOS: sign out", "Meta+Shift+E"],
    ["toasts-focus", "taOS: focus the notifications", "Meta+Shift+N"],
    ["bar-menu", "taOS: the current app's menu", "Meta+F10"]
];
keys.forEach(function (k) {
    registerShortcut("taOS: " + k[0], k[1], k[2], function () { callDBus(SVC, PATH, IFACE, "Run", k[0]); });
});

changed();
print("taos-bridge: loaded, " + all.length + " windows");
