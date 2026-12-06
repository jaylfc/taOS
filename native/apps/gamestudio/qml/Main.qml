// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import Taos.Game 1.0

// Game Studio. Desktop: a sidebar of rooms, the room, and the agent on the right. Ultrawide: the same three
// panes with the room's content held to a centred block. Phone width: a tab bar at the bottom, one thing at a
// time, the agent as its own tab. The window only presents: every action is an operation of the taos-game engine.
TaosWindow {
    id: win
    width: Math.min(1560, Math.max(960, Screen.width - 80))
    height: Math.min(960, Math.max(620, Screen.height - 200))
    minimumWidth: 360
    minimumHeight: 560
    title: qsTr("Game Studio")
    objectName: "gameStudioWindow"

    property string room: "home"
    property bool agentOpen: true
    property bool agentPopped: false
    // the one place the window decides its layout from its own width
    readonly property bool narrow: width < 760
    readonly property bool xwide: width >= 2400
    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool hasProject: GameStudio.currentId !== ""

    readonly property var rooms: [
        {id: "home", text: qsTr("Home"), glyph: "home"},
        {id: "create", text: qsTr("Create"), glyph: "wand"},
        {id: "play", text: qsTr("Play"), glyph: "play"},
        {id: "shape", text: qsTr("Shape"), glyph: "layers"},
        {id: "assets", text: qsTr("Assets"), glyph: "box"},
        {id: "team", text: qsTr("Team"), glyph: "users"},
        {id: "publish", text: qsTr("Publish"), glyph: "upload"}]
    readonly property var phoneTabs: [
        {id: "home", text: qsTr("Projects"), glyph: "home"},
        {id: "create", text: qsTr("Create"), glyph: "wand"},
        {id: "agent", text: qsTr("Agent"), glyph: "sparkles"},
        {id: "assets", text: qsTr("Assets"), glyph: "box"},
        {id: "more", text: qsTr("More"), glyph: "more"}]
    readonly property var moreRooms: ["play", "shape", "team", "publish"]
    readonly property var examples: [
        qsTr("Add a second ledge above the gap, with a gem on it."),
        qsTr("Make the level a little easier near the start."),
        qsTr("Move the finish further away and add a hazard before it.")]

    function go(id) { room = id }
    function roomTitle(id) { for (const r of rooms) if (r.id === id) return r.text; return "" }
    function openProject(id, then) { if (GameStudio.openProject(id)) go(then || "shape") }
    function askAgent(text) {
        if (narrow) go("agent"); else { agentOpen = true }
        Qt.callLater(() => (agentPopped ? poppedPanel : dockedPanel).prefill(text || ""))
    }
    function argValue(args, name) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === name && i + 1 < args.length) return args[i + 1]
            if (args[i].indexOf(name + "=") === 0) return args[i].substring(name.length + 1)
        }
        return ""
    }
    // Launch flags (also what the picture and test scripts use): --project <id> --room <id> --template <id>
    // --asset <id> --panel import|create --filter <kind> --prompt <text> --no-agent --preview
    function applyArgs(args) {
        if (args.indexOf("--no-agent") >= 0) agentOpen = false
        const p = argValue(args, "--project")
        if (p !== "") GameStudio.openProject(p)
        const r = argValue(args, "--room")
        if (r !== "") room = r
        const t = argValue(args, "--template")
        if (t !== "") createPage.templateId = t
        const pr = argValue(args, "--prompt")
        if (pr !== "") createPage.prompt = pr
        const f = argValue(args, "--filter")
        if (f !== "") assetsPage.kind = f
        const a = argValue(args, "--asset")
        if (a !== "") assetsPage.openAsset(a)
        const pn = argValue(args, "--panel")
        if (pn !== "") assetsPage.panel = pn
        if (args.indexOf("--preview") >= 0) Qt.callLater(() => GameStudio.startPreview())
    }
    Component.onCompleted: applyArgs(Taos.arguments)
    Connections {
        target: Taos
        function onActivated(args) { win.applyArgs(args); win.raise(); win.requestActivate() }
    }
    Binding { target: GameStudio.chat; property: "signedIn"; value: win.signedIn }

    Shortcut { sequence: "Ctrl+1"; onActivated: win.go("home") }
    Shortcut { sequence: "Ctrl+2"; onActivated: win.go("create") }
    Shortcut { sequence: "Ctrl+3"; onActivated: win.go("play") }
    Shortcut { sequence: "Ctrl+4"; onActivated: win.go("shape") }
    Shortcut { sequence: "Ctrl+5"; onActivated: win.go("assets") }
    Shortcut { sequence: "Ctrl+6"; onActivated: win.go("team") }
    Shortcut { sequence: "Ctrl+7"; onActivated: win.go("publish") }
    Shortcut { sequence: "Ctrl+N"; onActivated: win.go("create") }
    Shortcut { sequence: "Ctrl+Shift+A"; onActivated: win.agentOpen = !win.agentOpen }
    Shortcut { sequence: "Ctrl+L"; onActivated: win.askAgent("") }

    // ---- sidebar (desktop and ultrawide)
    Item {
        id: sidebar
        objectName: "sidebar"
        visible: !win.narrow
        width: visible ? (win.xwide ? 248 : 232) : 0
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        Rectangle { anchors { right: parent.right; top: parent.top; bottom: parent.bottom } width: 1; color: Look.hairline }
        ColumnLayout {
            anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3; topMargin: Look.space4; bottomMargin: Look.space3 }
            spacing: Look.space3
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: Look.space2
                spacing: Look.space3
                Rectangle {
                    width: 32; height: 32; radius: Look.radiusCard - 5
                    color: Look.field; border.width: 1; border.color: Look.hairline
                    Glyph { anchors.centerIn: parent; name: "gamepad"; size: 18; stroke: 1.8; color: Look.text }
                }
                ColumnLayout {
                    spacing: 0
                    TaosText { text: qsTr("Game Studio"); font.pixelSize: Look.bodyLarge; font.weight: Font.DemiBold }
                    TaosText { text: qsTr("On this computer"); font.pixelSize: Look.caption; color: Look.textTertiary }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.topMargin: Look.space2
                spacing: 2
                Repeater {
                    model: win.rooms
                    delegate: SidebarItem {
                        required property var modelData
                        Layout.fillWidth: true
                        objectName: "room-" + modelData.id
                        text: modelData.text
                        glyph: modelData.glyph
                        current: win.room === modelData.id
                        count: modelData.id === "assets" && win.hasProject && GameStudio.assets.length > 0 ? String(GameStudio.assets.length) : ""
                        onClicked: win.go(modelData.id)
                        Keys.onDownPressed: nextItemInFocusChain(true).forceActiveFocus()
                        Keys.onUpPressed: nextItemInFocusChain(false).forceActiveFocus()
                    }
                }
            }
            Item { Layout.fillHeight: true }
            SidebarItem {
                Layout.fillWidth: true
                objectName: "agentToggle"
                text: qsTr("Agent")
                glyph: "sparkles"
                count: GameStudio.chat.openProposals > 0 ? String(GameStudio.chat.openProposals) : ""
                current: win.agentOpen && !win.agentPopped
                onClicked: { if (win.agentPopped) win.agentPopped = false; else win.agentOpen = !win.agentOpen }
            }
            // the open project, always in sight
            GlassPanel {
                Layout.fillWidth: true
                implicitHeight: 56
                radius: Look.radiusCard - 2
                Accessible.role: Accessible.StaticText
                Accessible.name: win.hasProject ? qsTr("Open project: %1").arg(GameStudio.current.title) : qsTr("No project open")
                RowLayout {
                    anchors { fill: parent; leftMargin: Look.space2; rightMargin: Look.space3 }
                    spacing: Look.space3
                    Item {
                        width: 64; height: 36
                        Rectangle { anchors.fill: parent; radius: Look.radiusControl - 2; color: Look.field; border.width: 1; border.color: Look.hairline }
                        Image { anchors { fill: parent; margins: 1 } visible: win.hasProject; source: win.hasProject ? GameStudio.current.cover : ""
                                sourceSize.width: 128; fillMode: Image.PreserveAspectCrop; asynchronous: true }
                        Glyph { anchors.centerIn: parent; visible: !win.hasProject; name: "folder"; size: 16; stroke: 1.8; color: Look.textTertiary }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        TaosText { text: win.hasProject ? GameStudio.current.title : qsTr("No game open"); Layout.fillWidth: true; elide: Text.ElideRight
                                   font.pixelSize: Look.body; font.weight: Font.DemiBold }
                        TaosText { text: win.hasProject ? GameStudio.current.templateTitle : qsTr("Pick one in Home"); Layout.fillWidth: true; elide: Text.ElideRight
                                   font.pixelSize: Look.small; color: Look.textSecondary }
                    }
                }
            }
        }
    }

    // ---- phone: a bar that names the room and leads back, for rooms reached through More
    Item {
        id: phoneBar
        objectName: "phoneBar"
        visible: win.narrow && win.moreRooms.indexOf(win.room) >= 0
        height: visible ? 44 : 0
        anchors { left: parent.left; right: parent.right; top: parent.top }
        RowLayout {
            anchors { fill: parent; leftMargin: Look.space2; rightMargin: Look.space4 }
            spacing: Look.space1
            TaosButton { variant: "ghost"; glyph: "chevron-left"; text: qsTr("More"); onClicked: win.go("more") }
            Item { Layout.fillWidth: true }
        }
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Look.hairline }
    }

    // ---- the room
    StackLayout {
        id: stack
        objectName: "roomStack"
        anchors {
            left: sidebar.right; top: phoneBar.bottom; bottom: win.narrow ? tabs.top : parent.bottom
            right: agentColumn.visible && !win.narrow ? agentColumn.left : parent.right
        }
        visible: !(win.narrow && win.room === "agent")
        readonly property var order: ["home", "create", "play", "shape", "assets", "team", "publish", "more"]
        currentIndex: Math.max(0, order.indexOf(win.room))
        HomePage { id: homePage; narrow: win.narrow
                   onOpenProject: (id) => win.openProject(id, "shape")
                   onOpenAssets: (id) => win.openProject(id, "assets")
                   onNewGame: (templateId) => { if (templateId !== "") createPage.templateId = templateId; win.go("create") } }
        CreatePage { id: createPage; narrow: win.narrow
                     onCreated: (id, prompt) => { win.go("shape"); GameStudio.startPreview(); if (prompt !== "") win.sendWhenReady(prompt) } }
        RoomSoon { narrow: win.narrow; glyph: "play"; title: qsTr("Play")
                   lead: qsTr("Play is where a game runs for real: on this device or another one of yours, with its controls on screen.")
                   points: [qsTr("Run the game on this computer, a phone or a small board in your cluster."),
                            qsTr("See frame time and memory while you play."),
                            qsTr("Record a short clip to attach to a proposal.")]
                   today: qsTr("Today the preview in Shape shows the game."); actionText: qsTr("Open Shape"); onAction: win.go("shape") }
        ShapePage { id: shapePage; narrow: win.narrow; active: win.room === "shape"
                    onGoHome: win.go("home"); onAskAgent: win.askAgent("") }
        AssetsPage { id: assetsPage; narrow: win.narrow; xwide: win.xwide; active: win.room === "assets"
                     onGoHome: win.go("home"); onAskedAgent: win.askAgent("") }
        RoomSoon { narrow: win.narrow; glyph: "users"; title: qsTr("Team")
                   lead: qsTr("Team is the history of a game: every change, who proposed it and what it looked like before and after.")
                   points: [qsTr("A timeline of accepted and rejected proposals."),
                            qsTr("Branches for work in progress, by you or an agent."),
                            qsTr("For shared projects: tasks, reviews and the people who helped.")]
                   today: qsTr("Today proposals arrive in the agent panel, one card each."); actionText: qsTr("Open the agent"); onAction: win.askAgent("") }
        RoomSoon { narrow: win.narrow; glyph: "upload"; title: qsTr("Publish")
                   lead: qsTr("Publish is the last step of the same flow: check the game, write its Store page and share it for free.")
                   points: [qsTr("Automatic checks that the game opens, runs and holds its frame rate."),
                            qsTr("A licence report built from the record every asset carries."),
                            qsTr("A Store page with pictures taken from your own play.")]
                   today: qsTr("Today the Assets room already shows which assets would hold a game back."); actionText: qsTr("Open Assets"); onAction: win.go("assets") }
        // phone: the rooms that do not have a tab of their own
        Page {
            narrow: true
            TaosText { text: qsTr("More"); font.pixelSize: Look.pageTitle; font.weight: Font.DemiBold
                       Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Repeater {
                    model: win.rooms.filter(r => win.moreRooms.indexOf(r.id) >= 0)
                    delegate: ListRow {
                        required property var modelData
                        Layout.fillWidth: true
                        objectName: "more-" + modelData.id
                        glyph: modelData.glyph
                        title: modelData.text
                        subtitle: modelData.id === "shape" ? qsTr("The preview and the scene") : qsTr("Not built yet: see what it will do")
                        onClicked: win.go(modelData.id)
                    }
                }
            }
        }
    }
    // the first idea goes to the agent as soon as the project's conversation is open
    property string pendingPrompt: ""
    function sendWhenReady(text) {
        if (GameStudio.chat.state === "ready") GameStudio.chat.send(text)
        else pendingPrompt = text
    }
    Connections {
        target: GameStudio.chat
        function onStateChanged() {
            if (win.pendingPrompt !== "" && GameStudio.chat.state === "ready") { GameStudio.chat.send(win.pendingPrompt); win.pendingPrompt = "" }
        }
    }

    // ---- the agent (right on desktop, its own tab on a phone)
    Item {
        id: agentColumn
        objectName: "agentColumn"
        visible: win.narrow ? win.room === "agent" : (win.agentOpen && !win.agentPopped)
        width: win.narrow ? win.width : (win.xwide ? 420 : 360)
        anchors { right: parent.right; top: parent.top; bottom: win.narrow ? tabs.top : parent.bottom }
        z: 2
        Rectangle { anchors.fill: parent; color: Look.ground }
        Rectangle { anchors { left: parent.left; top: parent.top; bottom: parent.bottom } width: win.narrow ? 0 : 1; color: Look.hairline }
        AgentChatPanel {
            id: dockedPanel
            anchors.fill: parent
            chat: GameStudio.chat
            studio: qsTr("Game Studio")
            examples: win.examples
            showPopOut: !win.narrow
            onPopOutRequested: win.agentPopped = true
            onSignInRequested: signIn.open()
        }
    }
    TaosWindow {
        id: agentWindow
        visible: win.agentPopped
        width: 420; height: 680
        minimumWidth: 320; minimumHeight: 420
        title: qsTr("Agent - Game Studio")
        objectName: "agentWindow"
        onClosing: win.agentPopped = false
        AgentChatPanel {
            id: poppedPanel
            anchors.fill: parent
            chat: GameStudio.chat
            studio: qsTr("Game Studio")
            examples: win.examples
            poppedOut: true
            onPopOutRequested: win.agentPopped = false
            onSignInRequested: signIn.open()
        }
    }
    SignInPopover { id: signIn; appName: qsTr("Game Studio") }

    // ---- tab bar (phone)
    BottomTabBar {
        id: tabs
        objectName: "phoneTabs"
        visible: win.narrow
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        model: win.phoneTabs
        currentId: win.moreRooms.indexOf(win.room) >= 0 ? "more" : win.room
        onActivated: (id) => win.room = id
    }
}
