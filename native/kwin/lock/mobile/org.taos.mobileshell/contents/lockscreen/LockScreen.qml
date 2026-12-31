// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS phone lock screen for kscreenlocker_greet (slice L1): the look and behaviour of the web lock screen
// (tinyagentos/routes/auth.py) on KWin's screen locker. Plain QtQuick only: no Plasma modules.
//
// What can unlock: the greeter's `authenticator` reporting success. Nothing else sets `unlocked`.
// What it sends: GET requests to the local taOS controller for the widgets below (never anything a person
// typed), and the torch POST. What it keeps: how many digits the last right PIN had, so that the next one is checked
// without a button. Never a digit. A failed or slow request hides that widget and never touches the keypad.
import QtCore
import Qt.labs.folderlistmodel
import QtQuick
import QtQuick.Shapes
import "icons.js" as Icons

Item {
    id: root

    // ---- inputs (the greeter sets none of them; the tests set them) -----------------------------------
    property string dataBase: "http://127.0.0.1:6969"
    property int fetchTimeoutMs: 4000
    // The greeter provides `authenticator` as a context property. It is read through this property so a
    // test can hand in a stub; a property named `authenticator` would hide the real one.
    property var auth: (typeof authenticator !== "undefined") ? authenticator : null
    property bool quitOnUnlock: true
    property bool autoFetch: true
    property bool tickClock: true
    property bool loadAvatars: true
    property date now: new Date()
    property var locale: Qt.locale()
    // The battery has no source the lock may read in L1 (it is limited to the controller GETs below), so
    // it stays hidden until a later slice gives it one.
    property int batteryPercent: -1
    // Unlock timing. PAM names its own delay after a wrong PIN; the fallback is for an authenticator that does not.
    property int retryFallbackMs: 3000
    property int retryMarginMs: 300
    property int idleCloseMs: 15000
    property int answerTimeoutMs: 20000
    property int buttonAfterMs: 3000          // digits that stand unchecked this long bring the Unlock button back
    // Its folder is made for this person alone (0700) by taos-kwin-session.
    property url pinMemoryFile: StandardPaths.writableLocation(StandardPaths.HomeLocation) + "/.local/state/taos/lock/pin.conf"

    // ---- state ----------------------------------------------------------------------------------------
    property bool _unlocked: false
    readonly property bool unlocked: _unlocked
    property bool keypadOpen: false
    property bool authBusy: false          // a PIN was handed to PAM and it has not answered yet
    property int _failDelayMs: 0
    readonly property bool retryWait: retryTimer.running
    property string pinMessage: ""
    property string currentView: "agents"
    property var weather: null
    property var agents: []
    property var alertGroups: []
    property var stats: null
    property bool torchAvailable: false
    property bool torchOn: false

    readonly property real u: width / 540
    readonly property color ink: "#EDEDEE"
    readonly property color inkDim: "#A3A3A8"
    readonly property color card: "#1E1E21"
    readonly property var allowedGets: ["/auth/lock-widgets", "/auth/lock-weather", "/auth/lock-stats",
                                        "/auth/lock-notifications", "/auth/lock-torch"]

    // ---- the only network calls ------------------------------------------------------------------------
    // GET one of allowedGets. Calls onOk(object) only for status 200 with a JSON object body; every other
    // outcome (refusal, error status, timeout, bad JSON, an exception while painting) calls onFail once.
    function getJson(path, onOk, onFail) {
        if (root.allowedGets.indexOf(path) < 0) { onFail(); return }
        var xhr = new XMLHttpRequest()
        var done = false
        function fail() { if (!done) { done = true; onFail() } }
        xhr.timeout = root.fetchTimeoutMs
        xhr.ontimeout = fail
        xhr.onerror = fail
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== XMLHttpRequest.DONE || done) return
            if (xhr.status !== 200) { fail(); return }
            var data
            try { data = JSON.parse(xhr.responseText) } catch (e) { fail(); return }
            if (data === null || typeof data !== "object") { fail(); return }
            done = true
            try { onOk(data) } catch (e2) { onFail() }
        }
        xhr.open("GET", root.dataBase + path)
        xhr.send()
    }

    function refreshWeather() {
        getJson("/auth/lock-weather", function (d) {
            if (typeof d.temp !== "number") throw new Error("no temperature")
            root.weather = d
        }, function () { root.weather = null })
    }
    function refreshAgents() {
        getJson("/auth/lock-widgets", function (d) {
            if (!Array.isArray(d.agents)) throw new Error("no agents")
            var out = []
            for (var i = 0; i < d.agents.length; i++) {
                var a = d.agents[i]
                if (a === null || typeof a !== "object") continue
                out.push({
                    name: String(a.name || "agent"),
                    status: String(a.status || "idle"),
                    avatar: String(a.avatar || ""),
                    system: a.system === true,
                    attention: a.attention === true
                })
            }
            root.agents = out
        }, function () { root.agents = [] })
    }
    function refreshAlerts() {
        getJson("/auth/lock-notifications", function (d) {
            if (!Array.isArray(d.groups)) throw new Error("no groups")
            var out = []
            for (var i = 0; i < d.groups.length; i++) {
                var g = d.groups[i]
                if (g === null || typeof g !== "object" || !Array.isArray(g.items)) continue
                for (var j = 0; j < g.items.length; j++) {
                    var it = g.items[j]
                    if (it === null || typeof it !== "object") continue
                    out.push({app: String(g.app || g.source || ""), title: String(it.title || ""), text: String(it.text || "")})
                }
            }
            root.alertGroups = out
        }, function () { root.alertGroups = [] })
    }
    function refreshStats() {
        getJson("/auth/lock-stats", function (d) { root.stats = d }, function () { root.stats = null })
    }
    function refreshTorch() {
        getJson("/auth/lock-torch", function (d) {
            if (typeof d.on !== "boolean") throw new Error("no state")
            root.torchOn = d.on
            root.torchAvailable = true
        }, function () { root.torchAvailable = false; root.torchOn = false })
    }
    function refreshAll() {
        refreshWeather(); refreshAgents(); refreshAlerts(); refreshTorch()
        if (root.currentView === "stats") refreshStats()
    }
    // The one write the lock makes: the web lock's torch call. The route needs no secret or session, only
    // a loopback caller and a non-simple request, which the two headers below make it.
    function setTorch(want) {
        if (!root.torchAvailable) return
        var xhr = new XMLHttpRequest()
        xhr.timeout = root.fetchTimeoutMs
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== XMLHttpRequest.DONE) return
            if (xhr.status !== 200) return
            try {
                var d = JSON.parse(xhr.responseText)
                if (d !== null && typeof d.on === "boolean") root.torchOn = d.on
            } catch (e) { }
        }
        xhr.open("POST", root.dataBase + "/auth/lock-torch")
        xhr.setRequestHeader("Content-Type", "application/json")
        xhr.setRequestHeader("X-taOS-Console", "1")
        xhr.send(JSON.stringify({on: want}))
    }

    // ---- no on-screen keyboard -------------------------------------------------------------------------
    // The PIN is entered on our own keypad. Under Plasma Mobile KWin shows the on-screen keyboard whenever
    // the window's focus object accepts input method queries, which would cover the bottom bar. So the
    // window's focus always rests on `focusSink`, a plain Item that does not accept input method, and the
    // keyboard is told to hide at the moments it could have been raised. No text item here, ever.
    Item { id: focusSink; objectName: "focus-sink"; focus: true }
    function noKeyboard() {
        if (!focusSink.activeFocus) focusSink.forceActiveFocus()
        Qt.inputMethod.hide()
    }
    function focusClass(it) { return it ? String(it).split("(")[0] : "null" }
    // Diagnostic for the handset sitting: read it from the greeter's journal.
    function logFocus() {
        var it = root.Window.activeFocusItem
        console.log("taos-lock-focus: " + root.focusClass(it) + " objectName=" + (it ? it.objectName : ""))
    }
    Window.onActiveFocusItemChanged: root.logFocus()
    Connections {
        target: root.Window.window
        ignoreUnknownSignals: true
        function onActiveChanged() { if (root.Window.window && root.Window.window.active) root.noKeyboard() }
    }

    // ---- unlock ----------------------------------------------------------------------------------------
    // An attempt is started when the keypad opens and when the delay after a failure is over, never from the failure
    // itself: kscreenlocker answers an attempt made during the delay with another failure at once, so restarting there
    // spins until the delay ends and refuses the right PIN meanwhile.
    function openKeypad() {
        if (root._unlocked || root.keypadOpen) return
        root.pinMessage = ""
        pad.clear()
        root.keypadOpen = true
        root.noKeyboard()
        if (root.auth && !root.retryWait) root.auth.startAuthenticating()
    }
    // authBusy stays as it is: PAM still owes an answer to a PIN that was sent before the keypad closed.
    function closeKeypad() {
        root.keypadOpen = false
        root.noKeyboard()
        root.pinMessage = ""
        pad.clear()
    }
    function submitPin(pin, byItself) {
        if (!root.auth || root.authBusy || root.retryWait || pin.length === 0) return
        root.authBusy = true
        root._sentLength = pin.length
        root._sentByItself = byItself === true
        root.pinMessage = ""
        pad.clear()                               // the digits leave the pad as they go to respond()
        root.auth.startAuthenticating()
        root.auth.respond(pin)
    }
    // Without a button: a PIN is handed over as soon as it has as many digits as the last right one. That number can be
    // out of date. A shorter new PIN never reaches it, so the button comes back when digits stand unchecked; a longer one
    // is refused too early, so after two refusals only the button checks, until an unlock has told the new number.
    Settings { id: pinMemory; location: root.pinMemoryFile; property int pinLength: 0 }
    readonly property int knownLength: pinMemory.pinLength > 0 && pinMemory.pinLength <= pad.maxDigits ? pinMemory.pinLength : 0
    property int _autoRefused: 0
    property int _sentLength: 0
    property bool _sentByItself: false
    property bool _digitsStand: false
    readonly property bool checksByItself: knownLength > 0 && _autoRefused < 2
    readonly property bool buttonShown: !checksByItself || _digitsStand
    // Written at once: a changed property alone waits for a timer, and the greeter ends right after the unlock.
    function rememberLength(n) {
        pinMemory.setValue("pinLength", n)
        pinMemory.sync()
        pinMemory.pinLength = n
    }
    function checkByItself() {
        if (!root.keypadOpen || !root.checksByItself || root.authBusy || root.retryWait || pad.pin.length !== root.knownLength) return
        root.submitPin(pad.pin, true)
    }
    Timer {
        id: standTimer
        interval: root.buttonAfterMs
        running: root.keypadOpen && pad.pin.length > 0 && !root.authBusy && !root.retryWait
        onTriggered: root._digitsStand = true
    }
    // Typed digits must not wait for the next person. Besides the lock request below, the keypad closes by itself
    // when no key was pressed for a while (well before the panel turns off).
    Timer {
        id: idleTimer
        interval: root.idleCloseMs
        running: root.keypadOpen && !root.authBusy
        onTriggered: root.closeKeypad()
    }
    Timer {
        id: retryTimer
        onTriggered: {
            if (root.keypadOpen && root.auth) root.auth.startAuthenticating()
            Qt.callLater(root.checkByItself)      // a whole PIN typed during the delay
        }
    }
    Timer {
        interval: root.answerTimeoutMs
        running: root.authBusy
        onTriggered: { root.authBusy = false; root.pinMessage = "Unlock did not respond. Try again." }
    }
    // The greeter writes this when KWin is asked to lock while already locked: before sleep (LockOnResume) and by
    // taos-screen-guard before the panel goes off. It goes back to false so that the next request is a change too.
    property bool locked: false
    onLockedChanged: { if (locked) { root.closeKeypad(); root.locked = false } }
    // The greeter hiding or leaving the foreground also drops the PIN and closes the keypad.
    property int appState: Qt.application.state
    onAppStateChanged: { if (appState !== Qt.ApplicationActive) root.closeKeypad() }
    onVisibleChanged: { if (!visible) root.closeKeypad() }
    Connections {
        target: root.auth
        ignoreUnknownSignals: true
        function onSucceeded() {
            root.authBusy = false
            pad.clear()
            // PAM can accept without asking for anything (a blank password under nullok): that is not an unlock.
            if (!root.auth.hadPrompt) { root.pinMessage = "No PIN is set."; return }
            root._unlocked = true
            if (root._sentLength > 0) root.rememberLength(root._sentLength)
            root._sentLength = 0
            root._autoRefused = 0
            if (root.quitOnUnlock) Qt.quit()
        }
        // Arrives just before failed(): how long PAM refuses the next attempt.
        function onLoginFailedDelayStarted(kind, authenticator, usec) {
            if (kind === 0) root._failDelayMs = Math.ceil(usec / 1000)
        }
        function onFailed(kind) {
            // Only the interactive (PIN) authenticator reports kind 0; the others are not ours to show.
            if (kind !== undefined && kind !== 0) return
            var tried = root.authBusy             // a cancelled attempt (suspend) fails too, with no PIN sent
            root.authBusy = false
            if (tried && root._sentByItself) root._autoRefused++
            root._sentLength = 0
            pad.clear()
            if (tried && root.keypadOpen) {
                root.pinMessage = "Wrong PIN. Try again."
                pad.shake()
            }
            root.noKeyboard()
            retryTimer.interval = (root._failDelayMs > 0 ? root._failDelayMs : root.retryFallbackMs) + root.retryMarginMs
            root._failDelayMs = 0
            retryTimer.restart()
        }
        function onInfoMessageChanged() { if (root.auth.infoMessage) root.pinMessage = root.auth.infoMessage }
        function onErrorMessageChanged() { if (root.auth.errorMessage) root.pinMessage = root.auth.errorMessage }
    }

    // ---- the swipe-up gesture ---------------------------------------------------------------------------
    // Armed over the whole resting screen except the feed, as on the web. Where the touch STARTS decides:
    // it is latched at touch start and never read again, because over a long drag the finger ends far
    // from where it landed and the end point would misjudge exactly the drag that must be excluded.
    function pointInFeed(sx, sy) {
        if (feedFlick.height <= 0) return false
        var p = feedFlick.mapFromItem(null, sx, sy)
        return p.x >= 0 && p.y >= 0 && p.x <= feedFlick.width && p.y <= feedFlick.height
    }
    function pointInBar(sx, sy) {
        var p = bar.mapFromItem(null, sx, sy)
        return p.x >= 0 && p.y >= 0 && p.x <= bar.width && p.y <= bar.height
    }
    PointHandler {
        id: swipe
        property real x0: 0
        property real y0: 0
        property real x1: 0
        property real y1: 0
        property bool startedInFeed: false
        onActiveChanged: {
            if (active) {
                x0 = point.scenePosition.x; y0 = point.scenePosition.y
                x1 = x0; y1 = y0
                startedInFeed = root.pointInFeed(x0, y0)
            } else {
                var dy = y1 - y0, dx = x1 - x0
                if (startedInFeed) return
                if (root.keypadOpen || root._unlocked) return
                // A tap that lands on the bar opens the keypad too.
                if (Math.abs(dx) < 10 * root.u && Math.abs(dy) < 10 * root.u) {
                    if (root.pointInBar(x0, y0)) root.openKeypad()
                    return
                }
                if (dy > -90 * root.u) return
                if (Math.abs(dx) > Math.abs(dy) * 0.6) return
                root.openKeypad()
            }
        }
        onPointChanged: { if (active) { x1 = point.scenePosition.x; y1 = point.scenePosition.y } }
    }

    readonly property url defaultWallpaper: "file:///usr/share/taos/wallpapers/neural/dark-1080x2400.jpg"
    property url wallpaperStateDir: StandardPaths.writableLocation(StandardPaths.HomeLocation) + "/.local/state/taos"
    property url ownWallpaperLink: wallpaperStateDir + "/current-wallpaper-own"
    property url wallpaperLink: wallpaperStateDir + "/current-wallpaper"
    // Only while the person chose a lock screen picture of their own; missing or unreadable, the desktop's shows.
    property url lockWallpaperLink: wallpaperStateDir + "/current-wallpaper-lock"
    property bool hasLockWallpaper: false
    property bool lockLoadFailed: false
    readonly property bool usingLockWallpaper: hasLockWallpaper && !lockLoadFailed
    property bool hasOwnWallpaper: false
    property bool hasWallpaperLink: false
    property bool ownLoadFailed: false
    property bool linkLoadFailed: false
    readonly property bool usingOwnWallpaper: !usingLockWallpaper && hasOwnWallpaper && !ownLoadFailed

    FolderListModel {
        id: wpStateModel
        folder: root.wallpaperStateDir
        showDirs: false
        showDotAndDotDot: false
        showHidden: false
        nameFilters: ["current-wallpaper", "current-wallpaper-own", "current-wallpaper-lock"]
        function syncLinks() {
            var own = false, cur = false, lock = false
            for (var i = 0; i < count; i++) {
                var n = get(i, "fileName")
                if (n === "current-wallpaper-own") own = true
                else if (n === "current-wallpaper") cur = true
                else if (n === "current-wallpaper-lock") lock = true
            }
            if (own !== root.hasOwnWallpaper) root.ownLoadFailed = false
            if (cur !== root.hasWallpaperLink) root.linkLoadFailed = false
            root.hasOwnWallpaper = own
            root.hasWallpaperLink = cur
            if (lock !== root.hasLockWallpaper) root.lockLoadFailed = false
            root.hasLockWallpaper = lock
        }
        onCountChanged: syncLinks()
        onStatusChanged: if (status === FolderListModel.Ready) syncLinks()
    }

    // ---- look ---------------------------------------------------------------------------------------------
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#141415" }
            GradientStop { position: 1.0; color: "#1D1D21" }
        }
    }
    Image {
        id: wallpaperImage
        objectName: "lock-wallpaper"
        anchors.fill: parent
        source: root.usingLockWallpaper ? root.lockWallpaperLink
              : (root.hasOwnWallpaper && !root.ownLoadFailed) ? root.ownWallpaperLink
              : (root.hasWallpaperLink && !root.linkLoadFailed) ? root.wallpaperLink
              : root.defaultWallpaper
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        cache: false
        opacity: status === Image.Ready ? 0.55 : 0
        onStatusChanged: {
            if (status === Image.Error) {
                if (source === root.lockWallpaperLink) root.lockLoadFailed = true
                else if (source === root.ownWallpaperLink) root.ownLoadFailed = true
                else if (source === root.wallpaperLink) root.linkLoadFailed = true
            }
        }
    }
    // 25% #0B0B0C over built-in dark wallpapers; strong layer over a theme's own picture (may be bright).
    Rectangle {
        objectName: "lock-wallpaper-scrim"
        anchors.fill: parent
        color: root.usingOwnWallpaper ? "#AD0B0B0C" : "#400B0B0C"
    }

    // status row: taOS centred, battery right
    Item {
        id: statusRow
        y: 24 * root.u; width: parent.width; height: 20 * root.u
        Text {
            anchors.centerIn: parent
            text: "taOS"; color: root.ink
            font.pixelSize: 14 * root.u; font.weight: Font.Bold
        }
        Text {
            objectName: "battery"
            visible: root.batteryPercent >= 0
            anchors.right: parent.right; anchors.rightMargin: 13 * root.u
            anchors.verticalCenter: parent.verticalCenter
            text: root.batteryPercent + "%"; color: root.ink
            font.pixelSize: 14 * root.u
        }
    }

    Column {
        id: stack
        y: 108 * root.u
        width: parent.width
        spacing: 4 * root.u

        Item {
            width: parent.width; height: 88 * root.u
            Text {
                objectName: "clock"
                anchors.centerIn: parent
                text: root.locale.toString(root.now, root.locale.timeFormat(Locale.ShortFormat))
                color: root.ink
                font.pixelSize: 88 * root.u; font.weight: Font.Normal
            }
        }
        Item {
            width: parent.width; height: 19 * root.u
            Text {
                objectName: "date"
                anchors.centerIn: parent
                text: root.locale.toString(root.now, "dddd, MMMM d")
                color: root.ink
                font.pixelSize: 16 * root.u; font.weight: Font.Medium
            }
        }
        // Weather: present only while the last reading was good. Any failure removes it.
        Item {
            id: weatherRow
            objectName: "weather"
            visible: root.weather !== null
            width: parent.width
            height: visible ? 60 * root.u : 0
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 10 * root.u
                spacing: 12 * root.u
                Glyph {
                    anchors.verticalCenter: parent.verticalCenter
                    size: 34 * root.u; color: root.ink
                    paths: root.weather ? (Icons.weather[root.weather.icon] || Icons.weather.cloud) : []
                }
                Column {
                    spacing: 1 * root.u
                    Row {
                        spacing: 9 * root.u
                        Text {
                            objectName: "weather-temp"
                            anchors.baseline: lbl.baseline
                            text: root.weather ? Math.round(root.weather.temp) + "°" : ""
                            textFormat: Text.PlainText
                            color: root.ink; font.pixelSize: 26 * root.u; font.weight: Font.Light
                        }
                        Text {
                            id: lbl
                            objectName: "weather-label"
                            text: root.weather ? String(root.weather.label || "") : ""
                            textFormat: Text.PlainText
                            color: root.ink; font.pixelSize: 15 * root.u; font.weight: Font.Medium
                        }
                    }
                    Text {
                        objectName: "weather-sub"
                        textFormat: Text.PlainText
                        color: root.ink; font.pixelSize: 13 * root.u
                        text: {
                            var w = root.weather
                            if (!w) return ""
                            var bits = []
                            if (typeof w.high === "number" && typeof w.low === "number")
                                bits.push("H:" + Math.round(w.high) + "° L:" + Math.round(w.low) + "°")
                            if (typeof w.wind === "number") bits.push(Math.round(w.wind) + " mph")
                            if (w.place) bits.push(String(w.place))
                            return bits.join(" · ")
                        }
                    }
                }
            }
        }
        // the seven view tabs
        Item {
            width: parent.width; height: 59 * root.u
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 18 * root.u
                Repeater {
                    model: Icons.viewOrder
                    Item {
                        id: tab
                        objectName: "tab-" + modelData.key
                        readonly property bool selected: root.currentView === modelData.key
                        width: 436 * root.u / 7; height: 41 * root.u
                        Glyph {
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: 7 * root.u
                            size: 22 * root.u
                            paths: Icons.views[modelData.key]
                            color: tab.selected ? "#F5FFFFFF" : "#6BFFFFFF"
                        }
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: 34 * root.u; width: 3 * root.u; height: width; radius: width / 2
                            color: "#F5FFFFFF"; opacity: tab.selected ? 1 : 0
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: {
                                root.currentView = modelData.key
                                if (modelData.key === "stats") root.refreshStats()
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- the feed ------------------------------------------------------------------------------------------
    Flickable {
        id: feedFlick
        objectName: "feed"
        x: (root.width - width) / 2
        y: stack.y + stack.height + 20 * root.u
        width: 436 * root.u
        height: Math.min(contentHeight, Math.max(0, unlockRow.y - 12 * root.u - y))
        contentWidth: width
        contentHeight: feedColumn.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height
        // Never hidden when empty: the panels below size themselves by `visible`, which is false inside a hidden
        // parent, so the feed would never get a height again. Empty, it is 0 high.

        Column {
            id: feedColumn
            width: parent.width
            spacing: 14 * root.u

            // Agents
            Repeater {
                model: root.currentView === "agents" ? root.agents : []
                Rectangle {
                    id: island
                    objectName: "agent-card"
                    readonly property string nm: modelData.name
                    readonly property bool busyNow: ["", "stopped", "idle", "exited", "error"].indexOf(modelData.status.trim().toLowerCase()) < 0
                    readonly property int hue: { var h = 0; for (var i = 0; i < nm.length; i++) h = (h * 31 + nm.charCodeAt(i)) % 360; return h }
                    readonly property string initials: {
                        var w = nm.trim().split(/\s+/)
                        if (!w[0]) return "?"
                        if (w.length === 1) return w[0].slice(0, 2).toUpperCase()
                        return (w[0][0] + w[w.length - 1][0]).toUpperCase()
                    }
                    readonly property bool avatarOk: root.loadAvatars && /^\/(static\/taos-logo\.png|auth\/lock-avatar\/[a-z0-9-]+)$/.test(modelData.avatar)
                    width: parent.width; height: 48 * root.u; radius: height / 2
                    color: root.card

                    Rectangle {
                        id: av
                        x: 7 * root.u; y: 7 * root.u; width: 34 * root.u; height: width; radius: width / 2
                        gradient: Gradient {
                            orientation: Gradient.Vertical
                            GradientStop { position: 0.0; color: modelData.system ? "#0F0F12" : Qt.hsla(island.hue / 360, 0.62, 0.58, 1) }
                            GradientStop { position: 1.0; color: modelData.system ? "#0F0F12" : Qt.hsla(((island.hue + 28) % 360) / 360, 0.58, 0.38, 1) }
                        }
                        Text {
                            anchors.centerIn: parent
                            visible: !(photo.status === Image.Ready) && !modelData.system
                            text: island.initials; textFormat: Text.PlainText
                            color: "white"; font.pixelSize: 13 * root.u; font.weight: Font.DemiBold
                        }
                        Image {
                            id: photo
                            anchors.fill: parent
                            anchors.margins: modelData.system ? 4 * root.u : 0
                            source: island.avatarOk ? root.dataBase + modelData.avatar : ""
                            fillMode: modelData.system ? Image.PreserveAspectFit : Image.PreserveAspectCrop
                            asynchronous: true
                        }
                        // Square image, round avatar: a ring in the card colour hides the corners.
                        Shape {
                            visible: photo.status === Image.Ready && !modelData.system
                            width: 34; height: 34; scale: root.u; transformOrigin: Item.TopLeft
                            ShapePath {
                                fillColor: root.card; strokeColor: "transparent"; fillRule: ShapePath.OddEvenFill
                                PathSvg { path: "M0 0H34V34H0Z M17 0A17 17 0 1 1 17 34A17 17 0 1 1 17 0Z" }
                            }
                        }
                    }
                    Column {
                        x: 69 * root.u
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - x - 100 * root.u
                        Text {
                            objectName: "agent-name"
                            width: parent.width; elide: Text.ElideRight
                            text: modelData.name; textFormat: Text.PlainText
                            color: "#EBFFFFFF"; font.pixelSize: 13.5 * root.u; font.weight: Font.DemiBold
                        }
                        Text {
                            objectName: "agent-status"
                            width: parent.width; elide: Text.ElideRight
                            text: modelData.status; textFormat: Text.PlainText
                            color: /^✓\s/.test(modelData.status) ? "#3DDC84" : (modelData.attention ? "#EBFFB020" : "#85FFFFFF")
                            font.pixelSize: 11.5 * root.u
                        }
                    }
                    Rectangle {
                        x: parent.width - 16 * root.u - 30 * root.u - 12 * root.u - width
                        anchors.verticalCenter: parent.verticalCenter
                        width: 7 * root.u; height: width; radius: width / 2
                        color: modelData.attention ? "#FFB020" : (island.busyNow ? "#3DDC84" : "#47FFFFFF")
                    }
                    // Dictation: drawn, inert in L1.
                    Rectangle {
                        objectName: "agent-mic"
                        x: parent.width - 16 * root.u - width; anchors.verticalCenter: parent.verticalCenter
                        width: 30 * root.u; height: width; radius: width / 2; color: "#12FFFFFF"
                        Glyph { anchors.centerIn: parent; size: 15 * root.u; paths: Icons.mic; color: "#9EFFFFFF" }
                    }
                }
            }

            // Alerts
            Repeater {
                model: root.currentView === "alerts" ? root.alertGroups : []
                Rectangle {
                    objectName: "alert-row"
                    width: parent.width; height: alertCol.height + 22 * root.u; radius: 18 * root.u
                    color: root.card
                    Column {
                        id: alertCol
                        x: 16 * root.u; y: 11 * root.u; width: parent.width - 32 * root.u; spacing: 2 * root.u
                        Text { width: parent.width; elide: Text.ElideRight; text: modelData.app.toUpperCase(); textFormat: Text.PlainText; color: "#85FFFFFF"; font.pixelSize: 11 * root.u }
                        Text { width: parent.width; elide: Text.ElideRight; text: modelData.title; textFormat: Text.PlainText; color: "#EBFFFFFF"; font.pixelSize: 13.5 * root.u; font.weight: Font.DemiBold }
                        Text { width: parent.width; elide: Text.ElideRight; text: modelData.text; textFormat: Text.PlainText; color: "#BDFFFFFF"; font.pixelSize: 12.5 * root.u }
                    }
                }
            }

            // System
            Rectangle {
                objectName: "stats-card"
                visible: root.currentView === "stats" && root.stats !== null
                width: parent.width; height: visible ? statsCol.height + 28 * root.u : 0
                radius: 18 * root.u; color: root.card
                Column {
                    id: statsCol
                    x: 16 * root.u; y: 14 * root.u; width: parent.width - 32 * root.u; spacing: 12 * root.u
                    Repeater {
                        model: root.statRows(root.stats)
                        Column {
                            width: statsCol.width; spacing: 6 * root.u
                            Item {
                                width: parent.width; height: 18 * root.u
                                Text { text: modelData.label; textFormat: Text.PlainText; color: "#8FFFFFFF"; font.pixelSize: 13 * root.u }
                                Text { anchors.right: parent.right; text: modelData.value; textFormat: Text.PlainText; color: "#EBFFFFFF"; font.pixelSize: 13 * root.u; font.weight: Font.Medium }
                            }
                            Rectangle {
                                width: parent.width; height: 4 * root.u; radius: height / 2; color: "#1AFFFFFF"
                                Rectangle { width: parent.width * modelData.pct / 100; height: parent.height; radius: height / 2; color: "#4C9AFF" }
                            }
                        }
                    }
                    Flow {
                        width: parent.width; spacing: 8 * root.u
                        Repeater {
                            model: root.dspChips(root.stats)
                            Rectangle {
                                width: chipText.width + 20 * root.u; height: 24 * root.u; radius: height / 2; color: "#12FFFFFF"
                                Text { id: chipText; anchors.centerIn: parent; text: modelData; textFormat: Text.PlainText; color: "#BDFFFFFF"; font.pixelSize: 12 * root.u }
                            }
                        }
                    }
                }
            }

            // Views that have nothing in L1
            Column {
                objectName: "empty-state"
                visible: ["projects", "mailbox", "phone", "apps"].indexOf(root.currentView) >= 0
                width: parent.width; height: visible ? implicitHeight + 34 * root.u : 0; spacing: 6 * root.u
                topPadding: 34 * root.u
                Text {
                    width: parent.width; horizontalAlignment: Text.AlignHCenter
                    text: { for (var i = 0; i < Icons.viewOrder.length; i++) if (Icons.viewOrder[i].key === root.currentView) return Icons.viewOrder[i].label; return "" }
                    color: "#9EFFFFFF"; font.pixelSize: 15 * root.u; font.weight: Font.DemiBold
                }
                Text {
                    width: parent.width; horizontalAlignment: Text.AlignHCenter
                    text: "Not on the lock screen yet"
                    color: "#61FFFFFF"; font.pixelSize: 14 * root.u
                }
            }
        }
    }

    function gib(kb) { return (kb / 1048576).toFixed(1) + " GB" }
    function statRows(d) {
        if (!d) return []
        var rows = []
        var cores = typeof d.cpu_cores === "number" ? " · " + d.cpu_cores + " cores" : ""
        var cpuOk = typeof d.cpu_percent === "number"
        rows.push({label: "CPU" + cores, value: cpuOk ? d.cpu_percent.toFixed(0) + "%" : "--", pct: cpuOk ? Math.max(0, Math.min(100, d.cpu_percent)) : 0})
        var m = d.memory
        if (m && typeof m.used_kb === "number" && typeof m.total_kb === "number")
            rows.push({label: "Memory", value: gib(m.used_kb) + " / " + gib(m.total_kb), pct: typeof m.percent === "number" ? Math.max(0, Math.min(100, m.percent)) : 0})
        else
            rows.push({label: "Memory", value: "--", pct: 0})
        var g = d.gpu
        if (g && typeof g.freq_hz === "number") {
            var mhz = Math.round(g.freq_hz / 1000000)
            var maxMhz = typeof g.max_freq_hz === "number" ? Math.round(g.max_freq_hz / 1000000) : 0
            rows.push({label: "GPU clock", value: maxMhz ? mhz + " / " + maxMhz + " MHz" : mhz + " MHz", pct: maxMhz ? Math.min(100, mhz * 100 / maxMhz) : 0})
        }
        return rows
    }
    function dspChips(d) {
        if (!d || !Array.isArray(d.dsps)) return []
        var out = []
        for (var i = 0; i < d.dsps.length; i++) {
            var x = d.dsps[i]
            if (x && typeof x === "object") out.push(String(x.name || "dsp") + " · " + String(x.state || "unknown"))
        }
        return out
    }

    // ---- bottom row: torch, swipe-up bar, camera ------------------------------------------------------------
    Item {
        id: unlockRow
        objectName: "unlock-row"
        x: 52 * root.u
        width: 436 * root.u; height: 46 * root.u
        y: root.height - 24 * root.u - height

        Rectangle {
            id: torchBtn
            objectName: "torch"
            width: 46 * root.u; height: width; radius: width / 2
            color: root.torchOn ? "white" : "#1FFFFFFF"
            opacity: root.torchAvailable ? 1 : 0.38
            Glyph { anchors.centerIn: parent; size: 21 * root.u; paths: Icons.torch; color: root.torchOn ? "#111111" : "#D1FFFFFF" }
            MouseArea { anchors.fill: parent; enabled: root.torchAvailable; onClicked: root.setTorch(!root.torchOn) }
        }
        // The bar: tap it, or swipe up from it, to raise the keypad (both read by the root PointHandler, since a
        // MouseArea here would take the touch and hide a swipe from the handler).
        Item {
            id: bar
            objectName: "unlock-bar"
            x: 54 * root.u; width: parent.width - 108 * root.u
            y: -12 * root.u; height: parent.height + 24 * root.u
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 12 * root.u + 8 * root.u
                width: 116 * root.u; height: 5 * root.u; radius: height / 2; color: "#6BFFFFFF"
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 12 * root.u + 25 * root.u
                text: "Swipe up to unlock"; color: root.ink
                font.pixelSize: 13.5 * root.u; font.weight: Font.Medium
            }
        }
        Rectangle {
            id: cameraBtn
            objectName: "camera"
            x: parent.width - width
            width: 46 * root.u; height: width; radius: width / 2; color: "#1FFFFFFF"
            // Inert in L1: a locked camera is a later security slice.
            Glyph { anchors.centerIn: parent; size: 21 * root.u; paths: Icons.camera; color: "#D1FFFFFF" }
        }
    }

    // ---- the keypad sheet -------------------------------------------------------------------------------------
    Rectangle {
        anchors.fill: parent
        color: "#99000000"
        visible: root.keypadOpen
        opacity: root.keypadOpen ? 1 : 0
    }
    Keypad {
        id: pad
        objectName: "keypad"
        anchors.fill: parent
        visible: root.keypadOpen
        u: root.u
        message: root.pinMessage
        busy: root.authBusy
        waiting: root.retryWait
        buttonShown: root.buttonShown
        onPinChanged: {
            if (idleTimer.running) idleTimer.restart()       // each key press starts the waits again
            if (standTimer.running) standTimer.restart()
            if (pin.length === 0) root._digitsStand = false
            Qt.callLater(root.checkByItself)
        }
        onSubmitted: function (pin) { root.submitPin(pin) }
        onCancelled: root.closeKeypad()
    }

    // ---- timers --------------------------------------------------------------------------------------------------
    Timer { interval: 1000; running: root.tickClock; repeat: true; onTriggered: root.now = new Date() }
    Timer { interval: 15000; running: root.autoFetch; repeat: true; onTriggered: { root.refreshAgents(); root.refreshAlerts() } }
    Timer { interval: 15 * 60 * 1000; running: root.autoFetch; repeat: true; onTriggered: root.refreshWeather() }
    Timer { interval: 5000; running: root.autoFetch && root.currentView === "stats"; repeat: true; onTriggered: root.refreshStats() }

    Component.onCompleted: {
        root.noKeyboard()
        root.logFocus()
        if (root.autoFetch) root.refreshAll()
    }
}
