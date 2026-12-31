// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import Taos.Store 1.0

// Store: apps, web apps, models, themes and plugins for this device. A face over the StoreEngine (catalogue, install
// state machine) and the web apps engine. Operate-mode UI: tokens only, words for every state, full keyboard use.
TaosWindow {
    id: win
    // 1500 x 950 where the screen has room; on a smaller one, leave space for the bar and the dock
    width: Math.min(1500, Math.max(900, Screen.width - 80))
    height: Math.min(950, Math.max(600, Screen.height - 200))
    minimumWidth: 340
    minimumHeight: 420
    title: qsTr("Store")
    objectName: "storeWindow"

    property string section: "discover"
    property string query: ""
    property string detailId: ""
    property string toastText: ""
    property alias engine: engine
    readonly property bool narrow: width < Look.storeNarrow
    readonly property bool phone: Look.phoneRoom(width)
    readonly property string shown: query !== "" && section === "discover" ? "search" : section
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    StoreEngine {
        id: engine
        objectName: "engine"
        session: Taos.session
        running: win.visible
        onToast: (text) => win.showToast(text)
    }

    SignInPopover { id: signIn; objectName: "signInPopover"; appName: qsTr("The Store") }
    function openSignIn() { signIn.open() }

    function showToast(text) { toastText = text; toastTimer.restart() }
    Timer { id: toastTimer; interval: 4500; onTriggered: win.toastText = "" }

    function go(sec) { section = sec === "webapps" ? "apps" : sec; detailId = "" }   // web apps had a section of their own once
    function openApp(id) { detailId = id }
    function search(text) { query = text; if (text !== "") detailId = "" }
    function argValue(args, name) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === name && i + 1 < args.length) return args[i + 1]
            if (args[i].indexOf(name + "=") === 0) return args[i].substring(name.length + 1)
        }
        return ""
    }
    function applyArgs(args) {
        const s = argValue(args, "--section")
        if (s !== "") go(s)
        const a = argValue(args, "--app")
        if (a !== "") detailId = a
        if (args.indexOf("--add-website") >= 0) addDialog.open()
    }
    Component.onCompleted: applyArgs(Taos.arguments)
    Connections {
        target: Taos
        function onActivated(args) { win.applyArgs(args); win.raise(); win.requestActivate() }
    }

    Shortcut { sequences: ["Ctrl+F", "/"]; onActivated: {
            if (win.narrow) win.detailId = "";   // the narrow search is on the list pages
            (win.narrow ? header.searchItem : side.searchItem).forceActiveFocus(Qt.ShortcutFocusReason)
        }
    }
    Shortcut { sequences: ["Ctrl+R", "F5"]; onActivated: engine.refresh() }
    Shortcut { sequence: "Ctrl+N"; onActivated: addDialog.open() }
    Shortcut { sequence: "Escape"; enabled: win.detailId !== ""; onActivated: win.detailId = "" }

    readonly property var sectionDefs: engine.revision >= 0 ? engine.sections : []
    // The desktop's shared session is missing or was refused: the one fix is to sign in (here, once, for every app)
    readonly property bool needsSignIn: !Taos.session.unreachable
        && (Taos.session.state === Session.SignedOut || engine.errorKind === "unauthenticated")
    readonly property string deviceText: {
        const p = engine.profileId
        if (Taos.session.unreachable) return qsTr("Cannot reach the controller")
        if (p === "") {
            if (win.needsSignIn) return qsTr("Signed out")
            return engine.usingSnapshot ? qsTr("Not connected") : qsTr("Reading this device")
        }
        // the profile id in words: abbreviations keep their capitals ("cpu-only" is "CPU only")
        const known = { cpu: "CPU", gpu: "GPU", npu: "NPU", ram: "RAM", vram: "VRAM", cuda: "CUDA", arm: "ARM", rocm: "ROCm", x86: "x86" }
        return p.split("-").map((w, i) => known[w] || (/^\d+gb$/.test(w) ? w.replace("gb", " GB") : i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w)).join(" ")
    }
    function countText(id) {
        if (engine.revision < 0 || id === "discover") return ""
        const n = engine.count(id)
        return n > 0 ? String(n) : ""
    }

    StoreSide {
        id: side
        visible: !win.narrow
        width: visible ? Look.storeSide : 0
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0   // under the window's "cannot reach" strip
        sections: win.sectionDefs
        current: win.section
        countText: (id) => win.countText(id)
        deviceText: win.deviceText
        needsSignIn: win.needsSignIn
        live: engine.loaded && !engine.usingSnapshot
        query: win.query
        onQueryChanged: win.search(query)
        onChosen: (id) => win.go(id)
        onSignIn: win.openSignIn()
    }

    Item {
        id: content
        anchors { left: side.right; right: parent.right; top: parent.top; bottom: parent.bottom }
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0

        // narrow: title, search and section pills on top (not over an app's own page)
        StoreHeader {
            id: header
            app: win
            visible: win.narrow && win.detailId === ""
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: visible ? implicitHeight : 0
        }
        StoreNotices {
            id: notices
            app: win
            engine: engine
            anchors { left: parent.left; right: parent.right; top: header.bottom }
        }

        Item {
            id: pageHost
            anchors { left: parent.left; right: parent.right; top: notices.bottom; bottom: parent.bottom }
            clip: true
            // restrained page change: a short fade
            NumberAnimation { id: fade; target: pageHost; property: "opacity"; from: 0; to: 1; duration: Look.base; easing.type: Look.ease }
            property string key: win.shown + "/" + win.detailId
            onKeyChanged: fade.restart()

            DiscoverPage { anchors.fill: parent; engine: engine; visible: win.shown === "discover" && win.detailId === ""
                           onOpenDetail: (id) => win.openApp(id); onGotoSection: (s) => win.go(s) }
            ListPage { anchors.fill: parent; engine: engine; section: "search"; title: qsTr("Results for “%1”").arg(win.query)
                       query: win.query; visible: win.shown === "search" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id) }
            ListPage { anchors.fill: parent; engine: engine; section: "apps"; title: qsTr("Apps"); query: win.query
                       blurb: qsTr("Apps for your desktop, your controller and the web, in one list.")
                       visible: win.shown === "apps" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id); onAddWebsite: addDialog.open() }
            ListPage { anchors.fill: parent; engine: engine; section: "agents"; title: qsTr("Agents"); query: win.query
                       blurb: qsTr("Agent frameworks: the harness an agent runs in.")
                       visible: win.shown === "agents" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id) }
            ListPage { anchors.fill: parent; engine: engine; section: "models"; title: qsTr("Models"); query: win.query
                       blurb: engine.profileId !== "" ? qsTr("Marked by how well they run on this device (%1).").arg(engine.profileId) : qsTr("Marked by how well they run on this device.")
                       visible: win.shown === "models" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id) }
            ListPage { anchors.fill: parent; engine: engine; section: "mcp"; title: qsTr("Tool servers"); query: win.query
                       blurb: qsTr("Tool servers your agents can call.")
                       visible: win.shown === "mcp" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id) }
            ThemesPage { anchors.fill: parent; engine: engine; query: win.query; visible: win.shown === "themes" && win.detailId === "" }
            ListPage { anchors.fill: parent; engine: engine; section: "plugins"; title: qsTr("Plugins"); query: win.query
                       blurb: qsTr("taOS plugins that add to your desktop.")
                       visible: win.shown === "plugins" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id) }
            ListPage { anchors.fill: parent; engine: engine; section: "studios"; title: qsTr("Studios"); query: win.query
                       visible: win.shown === "studios" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id) }
            InstalledPage { anchors.fill: parent; engine: engine; query: win.query; visible: win.shown === "installed" && win.detailId === ""
                            onOpenDetail: (id) => win.openApp(id); onGotoSection: (s) => win.go(s) }
            ListPage { anchors.fill: parent; engine: engine; section: "updates"; title: qsTr("Updates"); query: win.query
                       blurb: qsTr("Installed apps with a newer version.")
                       visible: win.shown === "updates" && win.detailId === ""; onOpenDetail: (id) => win.openApp(id) }
            DetailPage { anchors.fill: parent; engine: engine; appId: win.detailId; visible: win.detailId !== ""
                         onBack: win.detailId = ""; onGotoSection: (s) => win.go(s) }
        }
    }

    AddWebsiteDialog { id: addDialog; engine: engine }

    // a short message that says what just happened
    Rectangle {
        id: toast
        objectName: "toast"
        visible: win.toastText !== ""
        anchors { horizontalCenter: content.horizontalCenter; bottom: parent.bottom; bottomMargin: 20 }
        width: Math.min(toastLabel.implicitWidth + 32, content.width - 40)
        height: toastLabel.implicitHeight + 20
        radius: Look.radius12
        color: Look.raised
        border.width: 1; border.color: Look.hairline
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Look.base } }
        Accessible.role: Accessible.AlertMessage
        Accessible.name: win.toastText
        TaosText { id: toastLabel; anchors.centerIn: parent; width: parent.width - 32; text: win.toastText; wrapMode: Text.Wrap
                   horizontalAlignment: Text.AlignHCenter }
    }
}
