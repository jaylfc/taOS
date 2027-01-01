// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The side column: title and "+", search and the filter button, the built-in
// agent, the list, and the states the list can be in.
SideList {
    id: side
    property var dir: null
    property string selected: ""
    property bool hiddenExpanded: false
    readonly property bool menuOpen: menu.visible
    signal chosen(string name)

    function focusSearch() { searchItem.forceActiveFocus() }
    function openMenu() { menu.open() }

    title: qsTr("Agents")
    actionGlyph: "plus"
    actionName: qsTr("New agent")
    onAction: dir.openWebWizard()
    searchName: qsTr("Search agents")
    searchObjectName: "searchField"
    onQueryChanged: dir.filterText = query
    // Down from the search box goes into the list; the box empties itself on Escape
    Keys.onDownPressed: (e) => { if (searchItem.activeFocus) list.enter(); else e.accepted = false }
    filterGlyph: "filter"
    filterActive: menu.filtersOn
    filterName: menu.filtersOn ? qsTr("Filtered: %1. Filter and view").arg(menu.summary) : qsTr("Filter and view")
    onFilter: menu.visible ? menu.close() : menu.open()

    FilterMenu { id: menu; dir: side.dir; anchor: side.filterItem }

    Chip {
        objectName: "pausedChip"
        Layout.leftMargin: 10
        visible: side.dir.loaded && !side.dir.live
        text: qsTr("paused")
        tone: "warning"
        accessibleName: qsTr("live updates paused")
    }

    AgentRow {
        objectName: "taosAgentRow"
        Layout.fillWidth: true
        visible: side.dir.loaded && side.dir.filterText === "" && !menu.filtersOn
        agentName: "taos-agent"
        name: qsTr("taOS Agent")
        agentState: "running"
        deviceName: side.dir.controllerLabel; deviceKind: "controller"; deviceReach: "online"
        selected: side.selected === "taos-agent"
        onClicked: side.chosen("taos-agent")
    }

    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true

        Column {
            objectName: "skeleton"
            visible: !side.dir.loaded && side.dir.errorText === ""
            width: parent.width
            spacing: Look.space2
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Loading agents")
            Repeater {
                model: 4
                Skeleton { width: parent.width; height: side.touch ? 64 : 54; radius: Look.radiusRow }
            }
        }

        AgentList {
            id: list
            objectName: "agentList"
            anchors.fill: parent
            visible: side.dir.loaded && count > 0
            dir: side.dir
            selected: side.selected
            onChosen: (name) => side.chosen(name)
        }

        // Single list-level touch controller (never tied to a delegate item).
        // mouseEnabled: false leaves all mouse clicks, right-clicks, hover, wheel, and mouse drag untouched.
        // Handles touch tap (select/toggle), quick swipe (scrolls contentY), hold >= 400ms (lift -> release menu / move drag),
        // and TouchCancel (cancels drag/hold, never sends a PUT).
        MultiPointTouchArea {
            id: listTouchArea
            anchors.fill: list
            z: 20
            enabled: list.visible
            mouseEnabled: false
            minimumTouchPoints: 1
            maximumTouchPoints: 1
            property bool swiping: false
            property real swipeStartContentY: 0
            property real pressX: 0
            property real pressY: 0
            touchPoints: [ TouchPoint { id: tp1 } ]
            onPressed: (pts) => {
                if (pts.length === 0) return
                const pt = pts[0]
                swiping = false
                swipeStartContentY = list.contentY
                pressX = pt.x
                pressY = pt.y
                list.onTouchPointUpdate({
                    pressed: true,
                    position: Qt.point(pt.x, pt.y),
                    pressPosition: Qt.point(pt.x, pt.y)
                })
            }
            onUpdated: (pts) => {
                if (pts.length === 0) return
                const pt = pts[0]
                const dx = Math.abs(pt.x - pressX)
                const dy = Math.abs(pt.y - pressY)
                if (list.heldRowKey === "" && list.dragKind === "" && (swiping || dx > 8 || dy > 8)) {
                    swiping = true
                    list.onTouchPointUpdate({
                        pressed: true,
                        position: Qt.point(pt.x, pt.y),
                        pressPosition: Qt.point(pressX, pressY)
                    })
                    const maxY = Math.max(0, list.contentHeight - list.height)
                    if (maxY > 0)
                        list.contentY = Math.max(0, Math.min(maxY, swipeStartContentY - (pt.y - pressY)))
                    return
                }
                list.onTouchPointUpdate({
                    pressed: true,
                    position: Qt.point(pt.x, pt.y),
                    pressPosition: Qt.point(pressX, pressY)
                })
            }
            onReleased: (pts) => {
                const wasSwiping = swiping
                const wasHeldOrDrag = (list.heldRowKey !== "" || list.dragKind !== "")
                swiping = false
                list.onTouchPointUpdate({
                    pressed: false,
                    position: Qt.point(pressX, pressY),
                    pressPosition: Qt.point(pressX, pressY)
                })
                if (!wasSwiping && !wasHeldOrDrag) {
                    const idx = list.indexAt(Math.max(1, pressX), pressY + list.contentY)
                    if (idx >= 0) {
                        const info = list.dir.flatRowInfo(idx)
                        if (info && info.rowKind === "agent") {
                            list.currentIndex = idx
                            list.chosen(info.name)
                        } else if (info && info.rowKind === "group") {
                            const gm = list.dir.groups.find(g => g.id === info.groupId)
                            list.dir.setGroupCollapsed(info.groupId, !(gm && gm.collapsed))
                        } else if (info && info.rowKind === "not-grouped") {
                            list.dir.notGroupedCollapsed = !list.dir.notGroupedCollapsed
                        }
                    }
                }
            }
            onCanceled: {
                swiping = false
                list.onTouchCancel()
            }
        }

        EmptyState {
            objectName: "noMatches"
            anchors.centerIn: parent
            width: parent.width - Look.space5
            visible: side.dir.loaded && side.dir.totalCount > 0 && list.count === 0
            glyph: "filter"
            title: qsTr("No agents match")
            detail: qsTr("Change the search or the filters.")
        }
        ColumnLayout {
            objectName: "emptyState"
            anchors.centerIn: parent
            // the shared part's text column is 320 wide and does not shrink: a hair more than the list, centred
            width: Math.min(parent.width + Look.space2, 340)
            visible: side.dir.loaded && side.dir.totalCount === 0 && side.dir.errorText === ""
            spacing: Look.space3
            EmptyState {
                Layout.fillWidth: true
                glyph: "inbox"
                title: side.dir.hiddenCount > 0 ? qsTr("All your agents are hidden") : qsTr("No agents of your own yet")
                detail: side.dir.hiddenCount > 0
                    ? qsTr("Open Hidden (%1) below to show them again.").arg(side.dir.hiddenCount)
                    : qsTr("An agent is an AI worker that runs in its own container, on the controller or another machine in your cluster. Deploy one from the web app. Deploying from this window is coming.")
            }
            PillButton {
                objectName: "openWizard"
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Open the web app to deploy")
                accessibleName: qsTr("Open the web app to deploy an agent")
                variant: "primary"
                big: true
                onClicked: side.dir.openWebWizard()
            }
        }
        ColumnLayout {
            objectName: "errorState"
            anchors.centerIn: parent
            width: Math.min(parent.width - Look.space5, 340)
            visible: side.dir.errorText !== "" && !side.dir.loaded
            spacing: Look.space3
            EmptyState {
                Layout.fillWidth: true
                glyph: side.dir.errorKind === "forbidden" ? "shield" : "alert"
                tone: side.dir.errorKind === "forbidden" ? "warning" : "danger"
                title: side.dir.errorKind === "forbidden" ? qsTr("You do not have access to agents")
                     : side.dir.errorKind === "network" ? qsTr("Can't reach the controller") : qsTr("Could not load agents")
                detail: side.dir.errorText
            }
            PillButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); big: true; onClicked: side.dir.refresh() }
        }
    }

    // Collapsible Hidden (n) footer at the bottom of the list
    ColumnLayout {
        id: hiddenSection
        objectName: "hiddenSection"
        Layout.fillWidth: true
        visible: side.dir.loaded && side.dir.hiddenCount > 0
        spacing: Look.space1

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: Look.hairline
        }

        C.AbstractButton {
            id: hiddenFooterBtn
            objectName: "hiddenFooterButton"
            Layout.fillWidth: true
            implicitHeight: side.touch ? Look.minHit : 32
            hoverEnabled: true
            focusPolicy: Qt.StrongFocus
            text: qsTr("Hidden (%1)").arg(side.dir.hiddenCount)
            Accessible.role: Accessible.Button
            Accessible.name: text
            Accessible.description: side.hiddenExpanded ? qsTr("Open. Press to close.") : qsTr("Closed. Press to open.")
            Accessible.onPressAction: clicked()
            onClicked: side.hiddenExpanded = !side.hiddenExpanded
            background: Rectangle {
                radius: Look.radiusControl
                color: hiddenFooterBtn.down ? Look.pressed : hiddenFooterBtn.hovered ? Look.hover : "transparent"
                border.width: hiddenFooterBtn.visualFocus ? 2 : 0
                border.color: Look.focusRing
            }
            contentItem: RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                spacing: 8
                Glyph {
                    name: "chevron-down"
                    rotation: side.hiddenExpanded ? 0 : -90
                    size: 14
                    stroke: 2.1
                    color: Look.textTertiary
                    Behavior on rotation { NumberAnimation { duration: Look.fast; easing.type: Look.ease } }
                }
                TaosText {
                    Layout.fillWidth: true
                    text: hiddenFooterBtn.text
                    elide: Text.ElideRight
                    font.pixelSize: Look.small
                    font.weight: Font.DemiBold
                    color: Look.textSecondary
                }
            }
        }

        ListView {
            id: hiddenList
            objectName: "hiddenAgentsList"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(contentHeight, Math.max(44, Math.round(side.height / 3)))
            visible: side.hiddenExpanded && side.dir.hiddenAgents.length > 0
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            spacing: Look.space1
            model: side.dir.hiddenAgents
            C.ScrollBar.vertical: TaosScrollBar { interactive: !side.touch }
            delegate: RowLayout {
                required property var modelData
                objectName: "hiddenRow_" + modelData.id
                width: hiddenList.width - 20
                x: 10
                spacing: Look.space2
                TaosText {
                    Layout.fillWidth: true
                    text: modelData.shownName || modelData.name || modelData.id
                    elide: Text.ElideRight
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                }
                PillButton {
                    objectName: "showAgain_" + modelData.id
                    text: qsTr("Show again")
                    accessibleName: qsTr("Show %1 again").arg(modelData.shownName || modelData.name || modelData.id)
                    onClicked: side.dir.setAgentHidden(modelData.id, false)
                }
            }
        }
    }

    RowLayout {
        objectName: "sideViewErrorBar"
        Layout.fillWidth: true
        Layout.leftMargin: 10
        Layout.rightMargin: 10
        visible: side.dir.viewActionError !== "" && side.selected === ""
        spacing: Look.space2
        Accessible.role: Accessible.AlertMessage
        Accessible.name: side.dir.viewActionError
        TaosText {
            Layout.fillWidth: true
            text: side.dir.viewActionError
            wrapMode: Text.Wrap
            color: Look.danger
            font.pixelSize: Look.small
        }
        PillButton {
            text: qsTr("Dismiss")
            onClicked: side.dir.clearViewActionError()
        }
    }

    // Undo bar shown after a drag reorder (auto-dismisses after 6s).
    Rectangle {
        id: dragUndoBar
        objectName: "dragUndoBar"
        Layout.fillWidth: true
        Layout.leftMargin: 8
        Layout.rightMargin: 8
        visible: side.dir.undoAvailable
        implicitHeight: undoRow.implicitHeight + Look.space2 * 2
        radius: Look.radiusControl
        color: Look.surface
        border.width: 1
        border.color: Look.hairline
        Accessible.role: Accessible.AlertMessage
        Accessible.name: side.dir.undoLabel

        Timer {
            id: undoTimer
            interval: 6000
            repeat: false
            running: side.dir.undoAvailable
            onTriggered: side.dir.dismissUndo()
        }
        Connections {
            target: side.dir
            function onUndoChanged() {
                if (side.dir.undoAvailable)
                    undoTimer.restart()
                else
                    undoTimer.stop()
            }
        }

        RowLayout {
            id: undoRow
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: Look.space3
            anchors.rightMargin: Look.space2
            spacing: Look.space2
            TaosText {
                Layout.fillWidth: true
                text: side.dir.undoLabel
                elide: Text.ElideRight
                font.pixelSize: Look.small
                color: Look.text
            }
            PillButton {
                objectName: "dragUndoButton"
                text: qsTr("Undo")
                variant: "primary"
                onClicked: side.dir.undoLastDrag()
            }
            RoundButton {
                objectName: "dragUndoDismiss"
                size: side.touch ? Look.minHit : 26
                glyph: "x"
                accessibleName: qsTr("Dismiss undo")
                onClicked: side.dir.dismissUndo()
            }
        }
    }

    // a failed refresh keeps the last list and says so
    TaosText {
        objectName: "staleBar"
        Layout.fillWidth: true
        visible: side.dir.loaded && side.dir.errorText !== ""
        text: qsTr("Could not refresh: %1").arg(side.dir.errorText)
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        color: Look.warning
        font.pixelSize: Look.small
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
}
