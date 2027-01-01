// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The rows of the agents the filters let through, grouped by device when asked.
// A group can be closed; its header counts the rows under it.
ListView {
    id: list
    property var dir: null
    property string selected: ""
    property var closed: ({})             // device name -> true
    property var counts: ({})             // device name -> rows in the filtered list
    signal chosen(string name)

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
    // Up and Down, over the rows that can be seen
    function moveRow(delta) {
        for (let i = currentIndex < 0 ? (delta > 0 ? 0 : count - 1) : currentIndex + delta; i >= 0 && i < count; i += delta) {
            if (isHidden(i)) continue
            currentIndex = i
            positionViewAtIndex(i, ListView.Contain)
            const item = itemAtIndex(i)
            if (item) item.row.forceActiveFocus(Qt.TabFocusReason)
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
            if (o) next[o.deviceName] = (next[o.deviceName] || 0) + 1
        }
        counts = next
    }

    Instantiator {
        id: rows
        model: list.dir.model
        delegate: QtObject {
            required property string deviceName
            onDeviceNameChanged: list.recount()
        }
        onObjectAdded: list.recount()
        onObjectRemoved: list.recount()
    }

    // The menu of a row: open it, write to it, organise (for all agents when supported), and what its own page offers.
    function openMenu(name, row, point) {
        const opts = [{ id: "open", text: qsTr("Open"), glyph: "sliders" }]
        if (dir.canMessage)
            opts.push({ id: "message", text: qsTr("Message"), glyph: "message" })
        if (dir.viewSupported && name !== "taos-agent") {
            opts.push({ id: "rename", text: qsTr("Rename"), glyph: "pencil" })
            opts.push({ id: "labels", text: qsTr("Labels"), glyph: "tag" })
            opts.push({ id: "hide", text: qsTr("Hide"), glyph: "eye-off" })
        }
        for (const act of dir.agent(name).actions || [])
            opts.push({ id: act, text: Tone.actionLabel(act), glyph: Tone.actionGlyph(act), danger: act === "stop" })
        menu.agent = name
        menu.row = row
        menu.options = opts.map(o => Object.assign({ enabled: true, reason: "" }, o))
        menu.openAt(row, point)
    }

    clip: true
    model: dir.model
    currentIndex: -1
    keyNavigationEnabled: false
    boundsBehavior: Flickable.StopAtBounds
    activeFocusOnTab: true
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Agents")
    Keys.onUpPressed: moveRow(-1)
    Keys.onDownPressed: moveRow(1)
    C.ScrollBar.vertical: TaosScrollBar { interactive: !Look.phoneRoom(Window.width) }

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
    add: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base } }
    displaced: Transition { NumberAnimation { properties: "y"; duration: Look.base; easing.type: Look.ease } }

    // A wrapper takes the roles: `name` is the agent's id there, while the row's own `name` is the words it shows.
    delegate: Item {
        id: cell
        required property int index
        required property string name
        required property string title
        required property string agentState
        required property string busy
        required property string actionError
        required property string ownerLabel
        required property string deviceName
        required property string deviceKind
        required property string deviceReach
        required property var labels
        readonly property Item row: line
        width: list.width
        visible: !(list.dir.groupByDevice && !!list.closed[deviceName])
        // the gap is part of the row, so a closed group leaves nothing behind
        height: visible ? line.implicitHeight + gap : 0
        readonly property int gap: 2
        // Guard against Qt software-backend Shape bleed from rows scrolled out of the viewport.
        readonly property bool inViewport: (y + height > list.contentY) && (y < list.contentY + list.height)
        AgentRow {
            id: line
            anchors.fill: parent
            anchors.bottomMargin: cell.gap
            opacity: cell.inViewport ? 1 : 0
            focus: true
            agentName: cell.name
            name: cell.title
            agentState: cell.agentState
            busyLabel: cell.busy !== "" ? list.dir.progressLabel(cell.busy) : ""
            errorText: cell.actionError
            ownerName: list.dir.isAdmin ? cell.ownerLabel : ""
            deviceName: cell.deviceName
            deviceKind: cell.deviceKind
            deviceReach: cell.deviceReach
            agentLabels: cell.labels || []
            selected: list.selected === cell.name
            onClicked: { list.currentIndex = cell.index; list.chosen(cell.name) }
            // no click follows a press and hold, and a list that starts to scroll takes the press away
            onPressAndHold: list.openMenu(cell.name, line, Qt.point(pressX, pressY))
            Keys.onMenuPressed: list.openMenu(cell.name, line, null)
            Keys.onPressed: (e) => {
                if (e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier)) { list.openMenu(cell.name, line, null); e.accepted = true }
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad   // a finger has no buttons: every tap would count
                onTapped: (point) => list.openMenu(cell.name, line, point.position)
            }
        }
    }

    MoveMenu {
        id: menu
        objectName: "agentMenu"
        property string agent: ""
        property Item row: null
        property string next: ""          // done when the menu is gone: while it fades it would take the focus away again
        function focusRow() { if (row) row.forceActiveFocus(Qt.TabFocusReason) }
        parent: list
        margins: sheet ? 0 : 8
        heading: sheet && agent !== "" ? list.dir.agent(agent).title || agent : ""
        sheet: Look.phoneRoom(list.Window.width)
        function run(id) {
            if (id === "open") { list.chosen(agent); return }
            if (id === "rename") {
                const a = list.dir.agent(agent)
                rowRenameSheet.agentId = a.id || ""
                rowRenameSheet.currentShownName = a.shown_name || a.display_name || agent
                rowRenameSheet.ownName = a.ownName || a.display_name || agent
                rowRenameSheet.handle = a.handle || ""
                rowRenameSheet.open()
                return
            }
            if (id === "labels") {
                const a = list.dir.agent(agent)
                rowLabelsSheet.agentId = a.id || ""
                rowLabelsSheet.agentTitle = a.shown_name || a.display_name || agent
                rowLabelsSheet.open()
                return
            }
            if (id === "hide") {
                const a = list.dir.agent(agent)
                if (a.id)
                    list.dir.setAgentHidden(a.id, true)
                return
            }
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
    RenameSheet {
        id: rowRenameSheet
        dir: list.dir
    }
    LabelsSheet {
        id: rowLabelsSheet
        dir: list.dir
    }
}
