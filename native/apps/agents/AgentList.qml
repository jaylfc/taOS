// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// ONE diff-updated ListView over dir.flatModel.
// Holds either flat agent rows (grouped by device when groupByDevice is on) or
// taOS Agent + coloured group headings + folded-filtered members + "Not grouped".
ListView {
    id: list
    property var dir: null
    property string selected: ""
    property var closed: ({})             // device name -> true
    property var counts: ({})             // device name -> rows in the filtered list
    readonly property bool filterActive: dir && (dir.filterText !== "" || dir.stateFilter !== "" || dir.deviceFilter !== "" || dir.labelFilter > 0)
    readonly property bool useCustomGroups: dir && dir.groups.length > 0 && !dir.groupByDevice
    readonly property bool canReorder: dir && !dir.incomplete && !dir.groupWriteBusy && !filterActive && !dir.groupByDevice
    readonly property string reorderReason: !dir ? ""
        : dir.groupWriteBusy ? qsTr("Saving...")
        : dir.incomplete ? qsTr("Waiting for all devices to load")
        : dir.groupByDevice ? qsTr("Turn off group by device to reorder")
        : filterActive ? qsTr("Clear search or filter to reorder")
        : ""
    property int menuGroupId: 0
    property string menuGroupName: ""
    property string menuGroupColour: ""
    // Drag-and-drop state (mouse move > 6px on desktop; press-and-hold then move on phone).
    property string dragKind: ""          // "" | "agent" | "group"
    property string dragRowKey: ""
    property string dragAgentId: ""
    property string dragAgentName: ""
    property int dragGroupId: 0
    property string dragLabel: ""
    property real dragPointerY: 0
    property int dropTargetGroupId: -1    // -1 none, 0 ungrouped, >0 group id
    property int dropTargetIndex: 0       // index inside group (or group index when dragKind === "group")
    property bool dropOnHeading: false    // true when hovering directly over a group heading
    property real dropLineY: -10          // list-viewport Y coordinate for dragDropLine
    property string heldRowKey: ""        // raised highlight on touch hold (before release or move)
    property var heldRowInfo: null
    property bool dragCanceled: false
    property real touchStartY: 0
    property real touchStartX: 0
    property bool touchActive: false
    property bool touchWasCanceled: false
    property bool touchDragCanceled: false
    property bool touchIgnored: false
    property bool touchMoved: false
    property bool touchMovedAfterHold: false
    property bool suppressNextClick: false
    signal chosen(string name)

    function clearLocalDrag() {
        dragKind = ""
        dragRowKey = ""
        dragAgentId = ""
        dragAgentName = ""
        dragGroupId = 0
        dragLabel = ""
        dropTargetGroupId = -1
        dropTargetIndex = 0
        dropOnHeading = false
        dropLineY = -10
        heldRowKey = ""
        heldRowInfo = null
        dragCanceled = false
        if (!touchActive)
            list.interactive = true
    }
    function startAgentDrag(agentId, agentName, label) {
        if (!canReorder || !agentId || agentName === "taos-agent") return false
        dragKind = "agent"
        dragRowKey = "agent:" + agentName
        dragAgentId = agentId
        dragAgentName = agentName
        dragGroupId = 0
        dragLabel = label || agentName
        heldRowKey = ""
        forceActiveFocus()
        dir.beginDrag()
        return true
    }
    function startGroupDrag(groupId, label) {
        if (!canReorder || groupId <= 0) return false
        dragKind = "group"
        dragRowKey = "group:" + groupId
        dragAgentId = ""
        dragAgentName = ""
        dragGroupId = groupId
        dragLabel = label || ""
        heldRowKey = ""
        forceActiveFocus()
        dir.beginDrag()
        return true
    }
    function cancelActiveDrag() {
        if (touchActive) {
            touchDragCanceled = true
            suppressNextClick = true
            heldRowKey = ""
            heldRowInfo = null
            list.interactive = false
        }
        if (dragKind === "" && !dir.dragging) return
        clearLocalDrag()
        dir.cancelDrag()
    }
    // #1 + #11: compute target purely from C++ flatModel (never visible delegates only).
    function updateDropAtY(viewY) {
        if (dragKind === "") return
        dragPointerY = viewY
        const docY = Math.max(0, Math.min(Math.max(0, list.contentHeight - 2), viewY + list.contentY))
        const probeX = Math.max(1, list.width * 0.5)
        let idx = list.indexAt(probeX, docY)
        if (idx < 0 && docY >= 4)
            idx = list.indexAt(probeX, docY - 4)
        if (idx < 0 && docY + 4 < list.contentHeight)
            idx = list.indexAt(probeX, docY + 4)
        let lowerHalf = false
        if (idx < 0) {
            if (list.count === 0) return
            idx = docY > list.contentY ? list.count - 1 : 0
            lowerHalf = docY > list.contentY
        } else {
            const it = list.itemAtIndex(idx)
            if (it && it.height > 0)
                lowerHalf = (docY >= it.y + it.height * 0.5)
        }
        const info = dir.dropTargetForFlatRow(idx, lowerHalf, dragKind === "group")
        const tGid = info.targetGroupId
        const tIdx = info.targetIndex
        const onHead = !!info.onHeader
        const afterRow = info.lineAfterRow
        dropTargetGroupId = tGid
        dropTargetIndex = tIdx
        dropOnHeading = onHead
        if (onHead || tGid < 0) {
            dropLineY = -10
            return
        }
        let lineY = 0
        if (afterRow >= 0) {
            const aIt = list.itemAtIndex(afterRow)
            if (aIt) {
                lineY = aIt.y + aIt.height - list.contentY
            } else {
                const nIt = list.itemAtIndex(afterRow + 1)
                if (nIt)
                    lineY = nIt.y - list.contentY
                else
                    lineY = Math.max(0, list.height - 2)
            }
        } else {
            const fIt = list.itemAtIndex(0)
            lineY = fIt ? fIt.y - list.contentY : 0
        }
        dropLineY = Math.max(0, Math.min(list.height - 2, lineY))
    }
    function commitDrop() {
        const k = dragKind
        const aid = dragAgentId
        const gid = dragGroupId
        const tGid = dropTargetGroupId
        const tIdx = dropTargetIndex
        clearLocalDrag()
        if (k === "agent" && tGid >= 0)
            dir.dropAgentAt(aid, tGid, tIdx)
        else if (k === "group" && tIdx >= 0)
            dir.dropGroupAt(gid, tIdx)
        else
            dir.cancelDrag()
    }

    onCanReorderChanged: if (!canReorder && (dragKind !== "" || dir.dragging)) Qt.callLater(cancelActiveDrag)
    onVisibleChanged: if (!visible && (dragKind !== "" || dir.dragging)) cancelActiveDrag()
    Connections {
        target: list.Window.window
        ignoreUnknownSignals: true
        function onActiveChanged() {
            if (list.Window.window && !list.Window.window.active && (list.dragKind !== "" || list.dir.dragging))
                list.cancelActiveDrag()
        }
    }
    Connections {
        target: list.dir
        function onStateChanged() {
            if (list.dragKind !== "" && list.dragRowKey !== "" && !list.dir.flatModelContainsKey(list.dragRowKey))
                list.cancelActiveDrag()
        }
    }

    // #2: edge auto-scroll timer active while dragging near top/bottom 48px.
    Timer {
        id: edgeScrollTimer
        interval: 16
        repeat: true
        running: list.dragKind !== ""
        onTriggered: {
            const edge = 48
            const maxY = Math.max(0, list.contentHeight - list.height)
            if (maxY <= 0) return
            let delta = 0
            if (list.dragPointerY < edge)
                delta = -Math.max(2, Math.round((edge - list.dragPointerY) * 0.35))
            else if (list.dragPointerY > list.height - edge)
                delta = Math.max(2, Math.round((list.dragPointerY - (list.height - edge)) * 0.35))
            if (delta !== 0) {
                const nextY = Math.max(0, Math.min(maxY, list.contentY + delta))
                if (nextY !== list.contentY) {
                    list.contentY = nextY
                    list.updateDropAtY(list.dragPointerY)
                }
            }
        }
    }

    // #2: allow wheel scrolling during active drag and refresh drop target.
    WheelHandler {
        enabled: list.dragKind !== ""
        onWheel: (event) => {
            const maxY = Math.max(0, list.contentHeight - list.height)
            if (maxY > 0) {
                list.contentY = Math.max(0, Math.min(maxY, list.contentY - event.angleDelta.y * 0.5))
                list.updateDropAtY(list.dragPointerY)
            }
            event.accepted = true
        }
    }

    // A+B: ONE list-level mouse DragHandler (never tied to a delegate item).
    DragHandler {
        id: listMouseDrag
        parent: list
        target: null
        enabled: list.canReorder
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        acceptedButtons: Qt.LeftButton
        dragThreshold: 6
        grabPermissions: PointerHandler.CanTakeOverFromAnything
        onActiveChanged: {
            if (active) {
                list.dragCanceled = false
                const pp = list.mapFromItem(null, centroid.scenePressPosition)
                const idx = list.indexAt(Math.max(1, pp.x), pp.y + list.contentY)
                if (idx < 0) return
                const info = list.dir.flatRowInfo(idx)
                if (!info || !info.rowKind) return
                if (info.rowKind === "agent" && info.name !== "taos-agent" && info.id !== "") {
                    list.startAgentDrag(info.id, info.name, info.title)
                    list.updateDropAtY(list.mapFromItem(null, centroid.scenePosition).y)
                } else if (info.rowKind === "group" && info.groupId > 0) {
                    list.startGroupDrag(info.groupId, info.groupName)
                    list.updateDropAtY(list.mapFromItem(null, centroid.scenePosition).y)
                }
            } else if (list.dragKind !== "") {
                if (list.dragCanceled)
                    list.cancelActiveDrag()
                else
                    list.commitDrop()
            }
        }
        onCentroidChanged: {
            if (active && list.dragKind !== "")
                list.updateDropAtY(list.mapFromItem(null, centroid.scenePosition).y)
        }
        onGrabChanged: (transition, point) => {
            if (transition === PointerDevice.CancelGrabExclusive || transition === PointerDevice.CancelGrabPassive) {
                list.dragCanceled = true
                if (list.dragKind !== "")
                    list.cancelActiveDrag()
            }
        }
        onCanceled: {
            list.dragCanceled = true
            list.cancelActiveDrag()
        }
    }

    // Passive PointHandler lifecycle driven from AgentSide.qml (uses activeChanged, never point.pressed).
    Timer {
        id: touchHoldTimer
        interval: 400
        repeat: false
        onTriggered: {
            if (!list.touchActive || list.touchIgnored || list.touchMoved || list.touchWasCanceled || list.touchDragCanceled || list.dragKind !== "")
                return
            const info = list.heldRowInfo
            if (!info || !info.rowKind || info.rowKind === "not-grouped")
                return
            list.suppressNextClick = true
            list.interactive = false
            list.heldRowKey = info.rowKey
        }
    }

    function touchBegin(px, py) {
        if (touchEndTimer.running) {
            touchEndTimer.stop()
            finishTouchEnd()
        }
        touchActive = true
        touchWasCanceled = false
        touchDragCanceled = false
        touchIgnored = false
        touchMoved = false
        touchMovedAfterHold = false
        suppressNextClick = false
        heldRowKey = ""
        heldRowInfo = null
        touchStartX = px
        touchStartY = py
        const idx = list.indexAt(Math.max(1, px), py + list.contentY)
        if (idx < 0) {
            touchIgnored = true
            return
        }
        const info = list.dir.flatRowInfo(idx)
        if (!info || !info.rowKind || info.rowKind === "not-grouped") {
            touchIgnored = true
            return
        }
        if (info.rowKind === "group") {
            const moreW = (Look.phoneRoom(list.Window.width) ? Look.minHit : 28) + 8
            if (px >= list.width - moreW) {
                touchIgnored = true
                return
            }
        }
        heldRowInfo = info
        touchHoldTimer.restart()
    }

    function touchMove(px, py) {
        if (!touchActive || touchIgnored || touchWasCanceled || touchDragCanceled)
            return
        const dx = Math.abs(px - touchStartX)
        const dy = Math.abs(py - touchStartY)
        if (heldRowKey === "" && dragKind === "") {
            // Quick swipe before hold finishes: let native ListView momentum flick take over.
            if (dx > 8 || dy > 8) {
                touchMoved = true
                touchHoldTimer.stop()
            }
            return
        }
        if (dragKind !== "") {
            updateDropAtY(py)
            return
        }
        if (heldRowKey !== "" && (dx > 8 || dy > 8)) {
            const info = heldRowInfo
            const draggable = canReorder && info
                && ((info.rowKind === "agent" && info.name !== "taos-agent" && info.id !== "")
                    || (info.rowKind === "group" && info.groupId > 0))
            if (draggable) {
                dragCanceled = false
                if (info.rowKind === "agent")
                    startAgentDrag(info.id, info.name, info.title)
                else
                    startGroupDrag(info.groupId, info.groupName)
                updateDropAtY(py)
            } else {
                // Filter / by-device / taos-agent: moving after hold cancels menu cleanly.
                touchMovedAfterHold = true
                heldRowKey = ""
                heldRowInfo = null
                list.interactive = true
            }
        }
    }

    // Defer finish by 0ms so onGrabChanged(CancelGrabPassive)/onCanceled from QEvent::TouchCancel
    // can cancel before commitDrop() or openMenu() runs.
    Timer {
        id: touchEndTimer
        interval: 0
        repeat: false
        onTriggered: list.finishTouchEnd()
    }

    function touchEnd() {
        touchHoldTimer.stop()
        touchEndTimer.restart()
    }

    function finishTouchEnd() {
        const wasCanceled = touchWasCanceled || touchDragCanceled
        const hadDrag = (dragKind !== "")
        const hadHeld = (heldRowKey !== "")
        const info = heldRowInfo
        const movedAfter = touchMovedAfterHold
        touchActive = false
        touchWasCanceled = false
        touchDragCanceled = false
        touchIgnored = false
        touchMoved = false
        touchMovedAfterHold = false
        heldRowKey = ""
        heldRowInfo = null
        if (hadDrag) {
            if (!wasCanceled && !dragCanceled)
                commitDrop()
            else
                cancelActiveDrag()
        } else if (hadHeld && !wasCanceled && !movedAfter && info) {
            if (info.rowKind === "group" && info.groupId > 0) {
                const gi = list.indexAt(Math.max(1, touchStartX), touchStartY + list.contentY)
                const gItem = gi >= 0 ? list.itemAtIndex(gi) : null
                list.openGroupMenu(info.groupId, info.groupName, info.groupColour || "", gItem || list)
            } else if (info.rowKind === "agent") {
                const ai = list.indexAt(Math.max(1, touchStartX), touchStartY + list.contentY)
                const aItem = ai >= 0 ? list.itemAtIndex(ai) : null
                list.openMenu(info.name, aItem || list, null)
            }
        }
        suppressNextClick = false
        list.interactive = true
    }

    function onTouchCancel() {
        touchHoldTimer.stop()
        touchEndTimer.stop()
        touchWasCanceled = true
        touchDragCanceled = true
        dragCanceled = true
        touchActive = false
        touchIgnored = false
        touchMoved = false
        touchMovedAfterHold = false
        suppressNextClick = false
        heldRowKey = ""
        heldRowInfo = null
        list.interactive = true
        if (dragKind !== "") {
            clearLocalDrag()
            dir.cancelDrag()
        }
    }

    function setClosed(device, on) {
        if (!!closed[device] === on) return
        const next = Object.assign({}, closed)
        next[device] = on
        closed = next
    }
    function isHidden(i) {
        const o = rows.objectAt(i)
        return dir.groupByDevice && o !== null && !!closed[o.deviceName]
    }
    function moveRow(delta) {
        forceActiveFocus()
        for (let i = currentIndex < 0 ? (delta > 0 ? 0 : count - 1) : currentIndex + delta; i >= 0 && i < count; i += delta) {
            if (isHidden(i)) continue
            currentIndex = i
            positionViewAtIndex(i, ListView.Contain)
            const item = itemAtIndex(i)
            if (item && item.focusTarget) item.focusTarget.forceActiveFocus(Qt.TabFocusReason)
            return
        }
    }
    function enter() {
        forceActiveFocus()
        if (currentIndex < 0) moveRow(1)
    }
    function recount() {
        const next = {}
        for (let i = 0; i < rows.count; i++) {
            const o = rows.objectAt(i)
            if (o && o.rowKind === "agent") next[o.deviceName] = (next[o.deviceName] || 0) + 1
        }
        counts = next
    }

    Instantiator {
        id: rows
        model: list.dir.flatModel
        delegate: QtObject {
            required property string rowKind
            required property string deviceName
            onDeviceNameChanged: list.recount()
        }
        onObjectAdded: list.recount()
        onObjectRemoved: list.recount()
    }

    function openMenu(name, row, point) {
        const a = dir.agent(name)
        const opts = [{ id: "open", text: qsTr("Open"), glyph: "sliders" }]
        if (dir.canMessage)
            opts.push({ id: "message", text: qsTr("Message"), glyph: "message" })
        if (dir.viewSupported && name !== "taos-agent" && a.id) {
            opts.push({ id: "rename", text: qsTr("Rename"), glyph: "pencil" })
            opts.push({
                id: "group", text: qsTr("Add to group"), glyph: "folder",
                enabled: !dir.incomplete && !dir.groupWriteBusy,
                reason: dir.groupWriteBusy ? qsTr("Saving...")
                      : dir.incomplete ? qsTr("Waiting for all devices to load") : ""
            })
            opts.push({ id: "labels", text: qsTr("Labels"), glyph: "tag" })
            opts.push({ id: "colour", text: qsTr("Colour"), glyph: "palette" })
            opts.push({
                id: "moveUp", text: qsTr("Move up"), glyph: "arrow-up",
                enabled: list.canReorder && dir.canMoveAgentUp(a.id),
                reason: !list.canReorder ? list.reorderReason : ""
            })
            opts.push({
                id: "moveDown", text: qsTr("Move down"), glyph: "arrow-down",
                enabled: list.canReorder && dir.canMoveAgentDown(a.id),
                reason: !list.canReorder ? list.reorderReason : ""
            })
            opts.push({ id: "hide", text: qsTr("Hide"), glyph: "eye-off" })
        }
        for (const act of a.actions || [])
            opts.push({ id: act, text: Tone.actionLabel(act), glyph: Tone.actionGlyph(act), danger: act === "stop" })
        menu.agent = name
        menu.row = row
        menu.options = opts.map(o => Object.assign({ enabled: true, reason: "" }, o))
        menu.openAt(row, point)
    }

    function openGroupMenu(gid, gname, gcolour, anchorItem) {
        menuGroupId = gid
        menuGroupName = gname
        menuGroupColour = gcolour || ""
        groupMenu.anchor = anchorItem
        groupMenu.open()
    }

    clip: true
    model: dir.flatModel
    currentIndex: -1
    keyNavigationEnabled: false
    boundsBehavior: Flickable.StopAtBounds
    activeFocusOnTab: true
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Agents")
    Keys.onUpPressed: moveRow(-1)
    Keys.onDownPressed: moveRow(1)
    Keys.onEscapePressed: if (dragKind !== "" || dir.dragging) cancelActiveDrag()
    C.ScrollBar.vertical: TaosScrollBar { interactive: !Look.phoneRoom(Window.width) }

    // Crisp 2px accent drop indicator line shown while dragging.
    Rectangle {
        id: dragDropLine
        objectName: "dragDropLine"
        z: 50
        visible: list.dragKind !== "" && !list.dropOnHeading && list.dropLineY >= 0
        x: 10
        width: Math.max(0, list.width - 20)
        y: list.dropLineY
        height: 2
        radius: 1
        color: Look.accent
    }

    section.property: dir.groupByDevice ? "deviceName" : ""
    section.criteria: ViewSection.FullString
    section.delegate: GroupHeader {
        id: head
        required property string section
        objectName: "deviceGroup"
        width: list.width
        title: section
        count: list.counts[section] || 0
        function sync() { open = !list.closed[section] }
        Component.onCompleted: sync()
        onSectionChanged: sync()
        onClicked: list.setClosed(section, !open)
    }
    move: Transition {
        NumberAnimation { properties: "y"; duration: Look.base; easing.type: Look.ease }
        NumberAnimation { property: "opacity"; to: 1; duration: 0 }
    }
    moveDisplaced: Transition {
        NumberAnimation { properties: "y"; duration: Look.base; easing.type: Look.ease }
        NumberAnimation { property: "opacity"; to: 1; duration: 0 }
    }
    displaced: Transition {
        NumberAnimation { properties: "y"; duration: Look.base; easing.type: Look.ease }
        NumberAnimation { property: "opacity"; to: 1; duration: 0 }
    }

    delegate: Item {
        id: cell
        required property int index
        required property string rowKey
        required property string rowKind
        required property string name
        required property string title
        required property string agentState
        required property string busy
        required property string actionError
        required property string ownerLabel
        required property string colour
        required property string deviceName
        required property string deviceKind
        required property string deviceReach
        required property var labels
        required property int groupId
        required property string groupName
        required property string groupColour
        required property int groupCount
        required property bool groupCollapsed
        readonly property bool isHeading: rowKind === "group" || rowKind === "not-grouped"
        readonly property bool isCustomGroup: rowKind === "group"
        readonly property Item row: line
        readonly property Item focusTarget: isHeading ? gToggle : line
        readonly property int gap: 2
        readonly property bool inViewport: (y + height > list.contentY) && (y < list.contentY + list.height)

        width: list.width
        visible: isHeading || !(list.dir.groupByDevice && !!list.closed[deviceName])
        height: visible ? (isHeading ? gHeaderRow.implicitHeight : line.implicitHeight) + gap : 0
        readonly property bool isBeingDragged: (list.dragKind === "agent" && !isHeading && list.dragAgentId !== "" && list.dragAgentId === cell.id)
                                            || (list.dragKind === "group" && isCustomGroup && list.dragGroupId === cell.groupId)
        readonly property bool isDropHeading: list.dragKind === "agent" && list.dropOnHeading && isHeading
                                           && ((isCustomGroup && list.dropTargetGroupId === cell.groupId)
                                               || (!isCustomGroup && list.dropTargetGroupId === 0))
        required property string id

        RowLayout {
            id: gHeaderRow
            objectName: cell.isCustomGroup ? ("customGroupHeader_" + cell.groupId) : "notGroupedSection"
            anchors.left: parent.left
            anchors.right: parent.right
            visible: cell.isHeading
            spacing: 2

            C.AbstractButton {
                id: gToggle
                objectName: cell.isCustomGroup ? ("customGroupToggle_" + cell.groupId) : "notGroupedToggle"
                Layout.fillWidth: true
                implicitHeight: Look.phoneRoom(Window.width) ? Look.minHit : 30
                leftPadding: 10
                rightPadding: cell.isCustomGroup ? 6 : 10
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                text: cell.groupName
                Accessible.role: Accessible.Heading
                Accessible.name: qsTr("%1, %2, %3")
                    .arg(cell.groupName)
                    .arg(cell.groupCount)
                    .arg(cell.groupCollapsed ? qsTr("collapsed") : qsTr("expanded"))
                onClicked: {
                    if (list.suppressNextClick) {
                        list.suppressNextClick = false
                        return
                    }
                    if (cell.isCustomGroup)
                        list.dir.setGroupCollapsed(cell.groupId, !cell.groupCollapsed)
                    else
                        list.dir.notGroupedCollapsed = !cell.groupCollapsed
                }
                Keys.onMenuPressed: if (cell.isCustomGroup) list.openGroupMenu(cell.groupId, cell.groupName, cell.groupColour, gMore)
                Keys.onPressed: (e) => {
                    if (cell.isCustomGroup && e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier)) {
                        list.openGroupMenu(cell.groupId, cell.groupName, cell.groupColour, gMore)
                        e.accepted = true
                    }
                }
                background: Rectangle {
                    radius: Look.radiusControl
                    color: gToggle.down ? Look.pressed : gToggle.hovered ? Look.hover : "transparent"
                    border.width: (cell.isDropHeading || list.heldRowKey === cell.rowKey) ? 2 : (gToggle.visualFocus ? 2 : 0)
                    border.color: (cell.isDropHeading || list.heldRowKey === cell.rowKey) ? Look.accent : Look.focusRing
                }
                contentItem: RowLayout {
                    spacing: 8
                    Glyph {
                        name: cell.groupCollapsed ? "chevron-right" : "chevron-down"
                        size: 13
                        stroke: 2.1
                        color: cell.isCustomGroup && cell.groupColour !== "" ? Look.hue(cell.groupColour) : Look.textSecondary
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: cell.groupName
                        elide: Text.ElideRight
                        font.pixelSize: Look.small
                        font.weight: Font.DemiBold
                        color: cell.isCustomGroup && cell.groupColour !== "" ? Look.hue(cell.groupColour) : Look.textSecondary
                    }
                    TaosText {
                        text: String(cell.groupCount)
                        tabular: true
                        font.pixelSize: Look.caption
                        color: Look.textTertiary
                    }
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                    onTapped: if (cell.isCustomGroup) list.openGroupMenu(cell.groupId, cell.groupName, cell.groupColour, gMore)
                }
            }

            RoundButton {
                id: gMore
                objectName: "customGroupMore_" + cell.groupId
                visible: cell.isCustomGroup
                size: Look.phoneRoom(Window.width) ? Look.minHit : 28
                glyph: "more"
                accessibleName: qsTr("Options for group %1").arg(cell.groupName)
                onClicked: list.openGroupMenu(cell.groupId, cell.groupName, cell.groupColour, gMore)
            }
        }

        AgentRow {
            id: line
            anchors.fill: parent
            anchors.bottomMargin: cell.gap
            visible: !cell.isHeading
            opacity: !cell.inViewport ? 0 : (cell.isBeingDragged ? 0.45 : 1)
            focus: true
            agentName: cell.name
            name: cell.title
            agentState: cell.agentState
            busyLabel: cell.busy !== "" ? list.dir.progressLabel(cell.busy) : ""
            errorText: cell.actionError
            ownerName: list.dir.isAdmin ? cell.ownerLabel : ""
            colourName: cell.colour || ""
            deviceName: cell.deviceName
            deviceKind: cell.deviceKind
            deviceReach: cell.deviceReach
            agentLabels: cell.labels || []
            selected: list.selected === cell.name
            onClicked: {
                if (list.suppressNextClick) {
                    list.suppressNextClick = false
                    return
                }
                if (list.heldRowKey === "" && list.dragKind === "") {
                    list.currentIndex = cell.index
                    list.chosen(cell.name)
                }
            }
            Keys.onMenuPressed: list.openMenu(cell.name, line, null)
            Keys.onPressed: (e) => {
                if (e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier)) { list.openMenu(cell.name, line, null); e.accepted = true }
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onTapped: (point) => list.openMenu(cell.name, line, point.position)
            }
            // Raised border while touch-held (before release opens menu or move drags).
            Rectangle {
                anchors.fill: parent
                radius: Look.radiusRow
                visible: list.heldRowKey === cell.rowKey
                color: "transparent"
                border.width: 2
                border.color: Look.accent
                z: 5
            }
        }
    }

    MoveMenu {
        id: menu
        objectName: "agentMenu"
        property string agent: ""
        property Item row: null
        property string next: ""
        function focusRow() { if (row) row.forceActiveFocus(Qt.TabFocusReason) }
        parent: list
        margins: sheet ? 0 : 8
        heading: sheet && agent !== "" ? list.dir.agent(agent).title || agent : ""
        sheet: Look.phoneRoom(list.Window.width)
        function run(id) {
            if (id === "open") { list.chosen(agent); return }
            const a = list.dir.agent(agent)
            if (id === "rename") {
                rowRenameSheet.agentId = a.id || ""
                rowRenameSheet.currentShownName = a.shown_name || a.display_name || agent
                rowRenameSheet.ownName = a.ownName || a.display_name || agent
                rowRenameSheet.handle = a.handle || ""
                rowRenameSheet.open()
                return
            }
            if (id === "group") {
                rowGroupPicker.agentId = a.id || ""
                rowGroupPicker.agentTitle = a.shown_name || a.display_name || agent
                rowGroupPicker.currentGroupId = a.group_id || 0
                rowGroupPicker.open()
                return
            }
            if (id === "labels") {
                rowLabelsSheet.agentId = a.id || ""
                rowLabelsSheet.agentTitle = a.shown_name || a.display_name || agent
                rowLabelsSheet.open()
                return
            }
            if (id === "colour") {
                rowColourSheet.targetAgentId = a.id || ""
                rowColourSheet.targetGroupId = 0
                rowColourSheet.heading = qsTr("Colour for %1").arg(a.shown_name || a.display_name || agent)
                rowColourSheet.currentColour = a.colour || ""
                rowColourSheet.open()
                return
            }
            if (id === "moveUp") { if (a.id) list.dir.moveAgentUp(a.id); return }
            if (id === "moveDown") { if (a.id) list.dir.moveAgentDown(a.id); return }
            if (id === "hide") { if (a.id) list.dir.setAgentHidden(a.id, true); return }
            if (Tone.needsConfirm(id)) { confirm.action = id; confirm.open(); return }
            focusRow()
            if (id === "message") list.dir.messageAgent(agent)
            else list.dir.act(agent, id)
        }
        onChosen: (id) => { if (visible) next = id; else run(id) }
        onClosed: {
            const id = next
            next = ""
            if (id === "") focusRow(); else run(id)
        }
    }

    GroupMenu {
        id: groupMenu
        canReorder: list.canReorder
        reorderReason: list.reorderReason
        canMoveUp: { list.dir.revision; return list.menuGroupId > 0 && list.dir.canMoveGroupUp(list.menuGroupId) }
        canMoveDown: { list.dir.revision; return list.menuGroupId > 0 && list.dir.canMoveGroupDown(list.menuGroupId) }
        onRenameRequested: groupRenameSheet.open()
        onColourRequested: {
            rowColourSheet.targetAgentId = ""
            rowColourSheet.targetGroupId = list.menuGroupId
            rowColourSheet.heading = qsTr("Colour for %1").arg(list.menuGroupName)
            rowColourSheet.currentColour = list.menuGroupColour
            rowColourSheet.open()
        }
        onMoveUpRequested: list.dir.moveGroupUp(list.menuGroupId)
        onMoveDownRequested: list.dir.moveGroupDown(list.menuGroupId)
        onDeleteRequested: deleteGroupConfirm.open()
    }

    FormSheet {
        id: groupRenameSheet
        title: qsTr("Rename group")
        boxName: "groupRenameSheet"
        boxWidth: 380
        onOpened: {
            groupRenameField.text = list.menuGroupName
            groupRenameField.forceActiveFocus()
            groupRenameField.selectAll()
        }
        TaosText {
            Layout.fillWidth: true
            text: qsTr("Rename group")
            font.pixelSize: Look.heading
            font.weight: Font.Bold
        }
        TaosField {
            id: groupRenameField
            objectName: "groupRenameField"
            Layout.fillWidth: true
            maximumLength: 24
            placeholderText: qsTr("Group name")
            onAccepted: {
                if (groupRenameField.text.trim() !== "")
                    list.dir.renameGroup(list.menuGroupId, groupRenameField.text.trim())
                groupRenameSheet.close()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            PillButton { text: qsTr("Cancel"); big: true; onClicked: groupRenameSheet.close() }
            PillButton {
                objectName: "groupRenameSave"
                text: qsTr("Save")
                big: true
                variant: "primary"
                enabled: groupRenameField.text.trim() !== ""
                onClicked: {
                    list.dir.renameGroup(list.menuGroupId, groupRenameField.text.trim())
                    groupRenameSheet.close()
                }
            }
        }
    }

    ConfirmSheet {
        id: deleteGroupConfirm
        objectName: "deleteGroupConfirm"
        title: qsTr("Delete group %1?").arg(list.menuGroupName)
        detail: qsTr("Agents in \"%1\" will stay under Not grouped.").arg(list.menuGroupName)
        confirmText: qsTr("Delete group")
        destructive: true
        onAccepted: {
            if (list.menuGroupId > 0)
                list.dir.deleteGroup(list.menuGroupId)
            close()
        }
    }

    ConfirmSheet {
        id: confirm
        objectName: "agentConfirm"
        property string action: ""
        title: qsTr("%1 %2?").arg(Tone.actionLabel(action)).arg(menu.agent !== "" ? list.dir.agent(menu.agent).title || menu.agent : "")
        detail: action === "stop" ? qsTr("Its container shuts down and it stops answering until you start it again.")
                                  : qsTr("Work in progress may be interrupted.")
        confirmText: Tone.actionLabel(action)
        destructive: true
        onClosed: menu.focusRow()
        onAccepted: { list.dir.act(menu.agent, action); close() }
    }
    RenameSheet { id: rowRenameSheet; dir: list.dir }
    GroupPickerSheet { id: rowGroupPicker; dir: list.dir }
    LabelsSheet { id: rowLabelsSheet; dir: list.dir }
    ColourSheet {
        id: rowColourSheet
        property string targetAgentId: ""
        property int targetGroupId: 0
        onPicked: (c) => {
            if (targetGroupId > 0)
                list.dir.setGroupColour(targetGroupId, c)
            else if (targetAgentId !== "")
                list.dir.setAgentColour(targetAgentId, c)
        }
    }
}
