// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Windows 700 px and wider: the sidebar of projects, the project's tabs, and the board with the card inspector
// beside it. Between 700 and 900 px the sidebar folds to icons and the inspector overlays the board from the right.
// On another tab the board's toolbar, strip and inspector step aside and `pageSlot` holds that tab's page.
FocusScope {
    id: root
    required property var engine
    required property var registry
    readonly property bool onBoard: registry.currentId === "board"
    readonly property bool stripFocused: strip.activeFocus
    property alias pageSlot: pageArea
    property bool mid: false
    property string cursorId: ""
    property string dropColumn: ""
    property string dragId: ""
    objectName: "desktopLayout"
    signal membersRequested()
    signal newProjectRequested()
    focus: true

    readonly property bool hasBoard: engine.state === "ready" || engine.state === "loading"
    readonly property bool noProjects: engine.state === "noprojects"
    readonly property bool inspectorOpen: engine.selectedCardId !== ""
    readonly property var activeView: engine.viewMode === "lanes" && !engine.myWork ? lanesView : kanbanView

    function openMenu(id, item) {
        moveMenu.cardId = id
        moveMenu.options = engine.moveOptionsFor(id)
        moveMenu.heading = engine.cardInfo(id).title || ""
        const p = item.mapToItem(root, 0, item.height)
        moveMenu.x = Math.max(8, Math.min(root.width - moveMenu.width - 8, p.x))
        moveMenu.y = Math.max(8, Math.min(root.height - 220, p.y + 4))
        moveMenu.open()
    }
    function moveCursor(dir) {
        const id = root.cursorId === "" ? engine.firstCardId() : engine.neighbor(root.cursorId, dir)
        if (id !== "") root.cursorId = id
    }
    function openNew() { if (engine.actionsEnabled && !engine.myWork) newCard.open() }
    function focusBoard() { keys.forceActiveFocus() }
    property alias toolbar: toolbar

    // ---- the keyboard path ----------------------------------------------------------------------
    FocusScope {
        id: keys
        anchors.fill: parent
        focus: true
        Keys.onPressed: (e) => {
            if (!root.onBoard) return   // the board's keys stay quiet behind another tab
            const none = !(e.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            if (e.key === Qt.Key_Left) root.moveCursor("left")
            else if (e.key === Qt.Key_Right) root.moveCursor("right")
            else if (e.key === Qt.Key_Up) root.moveCursor("up")
            else if (e.key === Qt.Key_Down) root.moveCursor("down")
            else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && root.cursorId !== "") engine.selectCard(root.cursorId)
            else if (e.key === Qt.Key_Escape) {
                if (engine.selectedCardId !== "") engine.clearSelection()
                else if (engine.activeFilterCount > 0) engine.clearFilters()
            }
            else if (!none) return
            else if (e.key === Qt.Key_N) root.openNew()
            else if (e.key === Qt.Key_C && root.cursorId !== "") engine.claim(root.cursorId)
            else if (e.key === Qt.Key_R && root.cursorId !== "") engine.release(root.cursorId)
            else if (e.key === Qt.Key_X && root.cursorId !== "") engine.close(root.cursorId)
            else if (e.key === Qt.Key_Slash) toolbar.search.forceActiveFocus()
            else if (e.key === Qt.Key_M && root.cursorId !== "") {
                const t = root.findTile(root.cursorId)
                root.openMenu(root.cursorId, t ? t : keys)
            }
            else return
            e.accepted = true
        }

        RowLayout {
            anchors.fill: parent
            spacing: 0
            Sidebar {
                Layout.fillHeight: true
                Layout.preferredWidth: root.mid ? 64 : 244
                engine: root.engine
                compact: root.mid
                onChosen: root.cursorId = ""
                onNewProjectRequested: root.newProjectRequested()
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0
                Toolbar {
                    id: toolbar
                    Layout.fillWidth: true
                    visible: root.onBoard && !root.noProjects   // no project, so no board to have tools for
                    engine: root.engine
                    onNewCardRequested: root.openNew()
                    onMembersRequested: root.membersRequested()
                }
                // the same title bar without the board's tools, for the other tabs
                RowLayout {
                    visible: !root.onBoard
                    Layout.fillWidth: true
                    Layout.preferredHeight: toolbar.implicitHeight
                    Layout.leftMargin: 16
                    Layout.rightMargin: 14
                    TaosText {
                        Layout.fillWidth: true
                        text: root.engine.selectedProjectName
                        font.pixelSize: Look.heading
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosButton {
                        objectName: "membersButton"
                        text: qsTr("Members")
                        glyph: "users"
                        accessibleName: qsTr("Members and invites")
                        onClicked: root.membersRequested()
                    }
                }
                TabStrip {
                    id: strip
                    Layout.fillWidth: true
                    visible: !root.engine.myWork && root.engine.selectedProjectId !== ""
                    registry: root.registry
                }
                StatusBanner {
                    Layout.fillWidth: true
                    objectName: "staleBanner"
                    tone: "warning"
                    glyph: "wifi-off"
                    text: root.onBoard && root.engine.stale ? qsTr("Your home device is out of reach. This is the board as of %1. Changes are off until it is back.").arg(root.engine.staleSince) : ""
                    actionText: qsTr("Try again")
                    onAction: root.engine.refresh()
                }
                StatusBanner {
                    Layout.fillWidth: true
                    objectName: "awayBanner"
                    tone: "accent"
                    glyph: "info"
                    text: root.onBoard && root.engine.changedAway > 0 ? qsTr("%n card(s) changed while you were away.", "", root.engine.changedAway) : ""
                    actionText: qsTr("Dismiss")
                    onAction: root.engine.dismissChangedAway()
                }
                StatusBanner {
                    Layout.fillWidth: true
                    objectName: "actionBanner"
                    tone: "danger"
                    glyph: "alert"
                    text: root.onBoard ? root.engine.actionError : ""
                    actionText: qsTr("Dismiss")
                    onAction: root.engine.clearActionError()
                }
                Item {
                    id: pageArea
                    visible: !root.onBoard
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
                Item {
                    visible: root.onBoard
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Board {
                        id: kanbanView
                        anchors.fill: parent
                        visible: root.hasBoard && root.activeView === kanbanView
                        engine: root.engine
                        loading: root.engine.state === "loading"
                        cursorId: root.cursorId
                        dropColumn: root.dropColumn
                        onMenuAt: (id, item) => root.openMenu(id, item)
                        onDragBegin: (id, p) => root.beginDrag(id, p)
                        onDragMove: (p) => root.moveDrag(p)
                        onDragEnd: (p) => root.endDrag(p)
                        onCursorTo: (id) => { root.cursorId = id; root.focusBoard() }
                        onTrayRequested: tray.open()
                    }
                    Lanes {
                        id: lanesView
                        anchors.fill: parent
                        visible: root.hasBoard && root.activeView === lanesView
                        engine: root.engine
                        cursorId: root.cursorId
                        dropColumn: root.dropColumn
                        onMenuAt: (id, item) => root.openMenu(id, item)
                        onDragBegin: (id, p) => root.beginDrag(id, p)
                        onDragMove: (p) => root.moveDrag(p)
                        onDragEnd: (p) => root.endDrag(p)
                        onCursorTo: (id) => { root.cursorId = id; root.focusBoard() }
                    }
                    StateCard {
                        anchors.fill: parent
                        visible: !root.hasBoard
                        engine: root.engine
                        onRetry: root.engine.refresh()
                        onNewCard: root.openNew()
                        onNewProject: root.newProjectRequested()
                    }
                    // an empty filter result in the lanes view says so too
                    EmptyState {
                        anchors.centerIn: parent
                        visible: root.hasBoard && root.engine.state === "ready" && root.engine.activeFilterCount > 0
                                 && root.engine.readyCount + root.engine.progressCount + root.engine.doneCount === 0
                        glyph: "search"
                        title: qsTr("No cards match")
                        detail: qsTr("Nothing on this board fits the filters or the search.")
                    }
                    TaosButton {
                        anchors { horizontalCenter: parent.horizontalCenter; verticalCenter: parent.verticalCenter; verticalCenterOffset: 90 }
                        visible: root.hasBoard && root.engine.state === "ready" && root.engine.activeFilterCount > 0
                                 && root.engine.readyCount + root.engine.progressCount + root.engine.doneCount === 0
                        text: qsTr("Clear filters")
                        onClicked: root.engine.clearFilters()
                    }
                }
            }
            CardInspector {
                id: inspector
                Layout.fillHeight: true
                Layout.preferredWidth: root.onBoard && root.inspectorOpen && !root.mid ? 400 : 0
                visible: root.onBoard && root.inspectorOpen && !root.mid
                engine: root.engine
                onMoveMenuRequested: (id, item) => root.openMenu(id, item)
                onOpenCard: (id) => { root.cursorId = id; root.engine.selectCard(id) }
                Behavior on Layout.preferredWidth { NumberAnimation { duration: Look.base; easing.type: Look.ease } }
            }
        }

        // the inspector as an overlay on a middle-width window
        Item {
            visible: root.onBoard && root.mid && root.inspectorOpen
            anchors { top: parent.top; bottom: parent.bottom; right: parent.right }
            width: Math.min(400, parent.width - 90)
            CardInspector {
                anchors.fill: parent
                engine: root.engine
                onMoveMenuRequested: (id, item) => root.openMenu(id, item)
                onOpenCard: (id) => { root.cursorId = id; root.engine.selectCard(id) }
            }
        }
    }

    // ---- drag and drop --------------------------------------------------------------------------
    Item {
        id: dragLayer
        anchors.fill: parent
        z: 50
        visible: root.dragId !== ""
        enabled: false
        property point grab: Qt.point(0, 0)
        CardTile {
            id: ghost
            width: 260
            scale: 1.04
            rotation: 1.2
            opacity: 0.96
            visible: root.dragId !== ""
            property var info: root.dragId !== "" ? root.engine.cardInfo(root.dragId) : ({})
            cardId: info.id || ""
            title: info.title || ""
            status: info.status || "open"
            priority: info.priority || 0
            priorityName: info.priorityName || ""
            labels: info.labels || []
            holder: info.holder || ""
            holderName: info.holderName || ""
            age: info.age || ""
            held: info.held || ""
            Rectangle { anchors.fill: parent; anchors.margins: -1; radius: 11; color: "transparent"; border.width: 2; border.color: Look.accent }
        }
    }
    function beginDrag(id, scenePos) {
        root.dragId = id
        const t = findTile(id)
        const p = t ? t.mapToItem(root, 0, 0) : Qt.point(scenePos.x, scenePos.y)
        const sp = root.mapFromItem(null, scenePos.x, scenePos.y)
        dragLayer.grab = Qt.point(sp.x - p.x, sp.y - p.y)
        ghost.width = t ? t.width : 260
        moveDrag(scenePos)
    }
    function moveDrag(scenePos) {
        const sp = root.mapFromItem(null, scenePos.x, scenePos.y)
        ghost.x = sp.x - dragLayer.grab.x
        ghost.y = sp.y - dragLayer.grab.y
        root.dropColumn = root.activeView.columnAt(scenePos)
    }
    function endDrag(scenePos) {
        const id = root.dragId, col = root.activeView.columnAt(scenePos)
        root.dragId = ""
        root.dropColumn = ""
        if (id !== "" && col !== "") root.engine.moveCard(id, col)
    }
    function findTile(id) {
        function walk(it) {
            if (!it) return null
            if (it.objectName === "tile-" + id && it.visible) return it
            for (let i = 0; i < it.children.length; i++) { const r = walk(it.children[i]); if (r) return r }
            return null
        }
        return walk(root.activeView)
    }

    // ---- dialogs ----------------------------------------------------------------------------------
    MoveMenu {
        id: moveMenu
        property string cardId: ""
        parent: C.Overlay.overlay
        onChosen: (opt) => root.engine.moveCard(cardId, opt)
        onClosed: root.focusBoard()
    }
    NewCard { id: newCard; parent: C.Overlay.overlay; engine: root.engine; onClosed: root.focusBoard() }
    TrayPanel { id: tray; parent: C.Overlay.overlay; engine: root.engine; cursorId: root.cursorId
                onMenuAt: (id, item) => root.openMenu(id, item) }
    JumpPalette { id: palette; parent: C.Overlay.overlay; engine: root.engine
                  onChosen: (id) => { root.registry.show("board"); root.cursorId = id; root.engine.selectCard(id) } onClosed: root.focusBoard() }
    Shortcut { sequences: ["Ctrl+K"]; onActivated: palette.open() }
    Connections {
        target: root.engine
        function onCardCreated(id) { root.cursorId = id; root.engine.selectCard(id) }
    }
    function openPalette() { palette.open() }
    function openTray() { tray.open() }
    property bool flagsDone: false
    function runFlags() {
        if (flagsDone) return
        flagsDone = true
        for (const f of engine.takeStartupFlags()) {
            if (f === "tray") tray.open()
            else if (f === "new") openNew()
            else if (f === "palette") palette.open()
            else if (f === "filters") toolbar.openFilters()
            else if (f.indexOf("menu:") === 0) { const id = f.substring(5); root.cursorId = id; const t = findTile(id); openMenu(id, t ? t : keys) }
        }
    }
    Connections {
        target: root.engine
        function onStateChanged() { if (root.engine.state === "ready") flagsTimer.start() }
    }
    Timer { id: flagsTimer; interval: 700; onTriggered: root.runFlags() }
    Component.onCompleted: { keys.forceActiveFocus(); if (engine.state === "ready") flagsTimer.start() }
}
