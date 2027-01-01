// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The rows of the agents the filters let through, grouped either by device
// (when groupByDevice is on) or by the person's own groups (when groups exist).
// When there are no groups and groupByDevice is off, no headings are shown.
ListView {
    id: list
    property var dir: null
    property string selected: ""
    property var closed: ({})             // device name -> true
    property bool notGroupedClosed: false
    property var counts: ({})             // device name -> rows in the filtered list
    readonly property bool filterActive: dir && (dir.filterText !== "" || dir.stateFilter !== "" || dir.deviceFilter !== "" || dir.labelFilter > 0)
    readonly property bool useCustomGroups: dir && dir.groups.length > 0 && !dir.groupByDevice
    readonly property bool canReorder: dir && !dir.incomplete && !filterActive && !dir.groupByDevice
    readonly property string reorderReason: !dir ? ""
        : dir.incomplete ? qsTr("Waiting for all devices to load")
        : dir.groupByDevice ? qsTr("Turn off group by device to reorder")
        : filterActive ? qsTr("Clear search or filter to reorder")
        : ""
    property int menuGroupId: 0
    property string menuGroupName: ""
    property string menuGroupColour: ""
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
    function moveRow(delta) {
        forceActiveFocus()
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

    // Filtered non-taos agents belonging to groupId (0 = ungrouped), ordered by server _sort_key.
    function agentsInGroup(groupId) {
        if (!dir) return []
        dir.revision // reactive dependency
        const groupIds = {}
        for (let g = 0; g < dir.groups.length; g++)
            groupIds[dir.groups[g].id] = true
        const out = []
        for (let i = 0; i < list.count; i++) {
            const item = list.model.index(i, 0)
            const id = list.model.data(item, roleId("id"))
            const name = list.model.data(item, roleId("name"))
            if (!name || name === "taos-agent" || id === "taos-agent") continue
            const rawGid = list.model.data(item, roleId("group_id"))
            const gid = (rawGid !== undefined && rawGid !== null && groupIds[rawGid]) ? rawGid : 0
            if (gid !== groupId) continue
            out.push({
                id: id,
                name: name,
                title: list.model.data(item, roleId("title")) || name,
                agentState: list.model.data(item, roleId("agentState")) || "",
                busy: list.model.data(item, roleId("busy")) || "",
                actionError: list.model.data(item, roleId("actionError")) || "",
                ownerLabel: list.model.data(item, roleId("ownerLabel")) || "",
                colour: list.model.data(item, roleId("colour")) || "",
                deviceName: list.model.data(item, roleId("deviceName")) || "",
                deviceKind: list.model.data(item, roleId("deviceKind")) || "",
                deviceReach: list.model.data(item, roleId("deviceReach")) || "",
                labels: list.model.data(item, roleId("labels")) || []
            })
        }
        return out
    }
    readonly property var ungroupedRows: useCustomGroups ? agentsInGroup(0) : []
    property var _roleCache: ({})
    function roleId(roleName) {
        if (_roleCache[roleName] !== undefined) return _roleCache[roleName]
        const r = list.model && list.model.roleOfName ? list.model.roleOfName(roleName) : -1
        if (r >= 0) _roleCache[roleName] = r
        return r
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

    // The row context / long-press menu: open, message, organise, lifecycle actions.
    function openMenu(name, row, point) {
        const a = dir.agent(name)
        const opts = [{ id: "open", text: qsTr("Open"), glyph: "sliders" }]
        if (dir.canMessage)
            opts.push({ id: "message", text: qsTr("Message"), glyph: "message" })
        if (dir.viewSupported && name !== "taos-agent" && a.id) {
            opts.push({ id: "rename", text: qsTr("Rename"), glyph: "pencil" })
            opts.push({ id: "group", text: qsTr("Add to group"), glyph: "folder" })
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

    function openGroupMenu(group, anchorItem) {
        menuGroupId = group.id
        menuGroupName = group.name
        menuGroupColour = group.colour || ""
        groupMenu.anchor = anchorItem
        groupMenu.open()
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
    C.ScrollBar.vertical: TaosScrollBar {
        visible: !list.useCustomGroups
        interactive: !Look.phoneRoom(Window.width)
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
    add: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base } }
    displaced: Transition { NumberAnimation { properties: "y"; duration: Look.base; easing.type: Look.ease } }

    delegate: Item {
        id: cell
        required property int index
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
        readonly property Item row: line
        width: list.width
        visible: !list.useCustomGroups && !(list.dir.groupByDevice && !!list.closed[deviceName])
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
            colourName: cell.colour || ""
            deviceName: cell.deviceName
            deviceKind: cell.deviceKind
            deviceReach: cell.deviceReach
            agentLabels: cell.labels || []
            selected: list.selected === cell.name
            onClicked: { list.currentIndex = cell.index; list.chosen(cell.name) }
            onPressAndHold: list.openMenu(cell.name, line, Qt.point(pressX, pressY))
            Keys.onMenuPressed: list.openMenu(cell.name, line, null)
            Keys.onPressed: (e) => {
                if (e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier)) { list.openMenu(cell.name, line, null); e.accepted = true }
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onTapped: (point) => list.openMenu(cell.name, line, point.position)
            }
        }
    }

    // ---- Custom person groups overlay (when dir.groups.length > 0 && !dir.groupByDevice) ----
    Flickable {
        id: customGroupsView
        objectName: "customGroupsView"
        anchors.fill: parent
        visible: list.useCustomGroups
        clip: true
        contentWidth: width
        contentHeight: customCol.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        C.ScrollBar.vertical: TaosScrollBar { interactive: !Look.phoneRoom(Window.width) }

        Column {
            id: customCol
            width: customGroupsView.width
            spacing: 2

            Repeater {
                model: list.useCustomGroups ? list.dir.groups : []
                delegate: Column {
                    id: groupBlock
                    required property var modelData
                    readonly property var members: list.agentsInGroup(modelData.id)
                    readonly property bool showGroup: !list.filterActive || members.length > 0
                    width: customCol.width
                    visible: showGroup
                    spacing: 2

                    RowLayout {
                        id: gHeaderRow
                        objectName: "customGroupHeader_" + groupBlock.modelData.id
                        width: groupBlock.width
                        spacing: 2

                        C.AbstractButton {
                            id: gToggle
                            objectName: "customGroupToggle_" + groupBlock.modelData.id
                            Layout.fillWidth: true
                            implicitHeight: Look.phoneRoom(Window.width) ? Look.minHit : 30
                            leftPadding: 10
                            rightPadding: 6
                            hoverEnabled: true
                            focusPolicy: Qt.StrongFocus
                            text: groupBlock.modelData.name
                            Accessible.role: Accessible.Heading
                            Accessible.name: qsTr("%1, %2").arg(groupBlock.modelData.name).arg(groupBlock.members.length)
                            onClicked: list.dir.setGroupCollapsed(groupBlock.modelData.id, !groupBlock.modelData.collapsed)
                            background: Rectangle {
                                radius: Look.radiusControl
                                color: gToggle.down ? Look.pressed : gToggle.hovered ? Look.hover : "transparent"
                                border.width: gToggle.visualFocus ? 2 : 0
                                border.color: Look.focusRing
                            }
                            contentItem: RowLayout {
                                spacing: 8
                                Glyph {
                                    name: groupBlock.modelData.collapsed ? "chevron-right" : "chevron-down"
                                    size: 13
                                    stroke: 2.1
                                    color: groupBlock.modelData.colour !== "" ? Look.hue(groupBlock.modelData.colour) : Look.textSecondary
                                }
                                TaosText {
                                    Layout.fillWidth: true
                                    text: groupBlock.modelData.name
                                    elide: Text.ElideRight
                                    font.pixelSize: Look.small
                                    font.weight: Font.DemiBold
                                    color: groupBlock.modelData.colour !== "" ? Look.hue(groupBlock.modelData.colour) : Look.textSecondary
                                }
                                TaosText {
                                    text: String(list.filterActive ? groupBlock.members.length : (groupBlock.modelData.count || groupBlock.members.length))
                                    tabular: true
                                    font.pixelSize: Look.caption
                                    color: Look.textTertiary
                                }
                            }
                            TapHandler {
                                acceptedButtons: Qt.RightButton
                                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                                onTapped: list.openGroupMenu(groupBlock.modelData, gMore)
                            }
                        }

                        RoundButton {
                            id: gMore
                            objectName: "customGroupMore_" + groupBlock.modelData.id
                            size: Look.phoneRoom(Window.width) ? Look.minHit : 28
                            glyph: "more"
                            accessibleName: qsTr("Options for group %1").arg(groupBlock.modelData.name)
                            onClicked: list.openGroupMenu(groupBlock.modelData, gMore)
                        }
                    }

                    Column {
                        width: groupBlock.width
                        visible: !groupBlock.modelData.collapsed
                        spacing: 2
                        Repeater {
                            model: groupBlock.members
                            delegate: AgentRow {
                                id: gRow
                                required property var modelData
                                width: groupBlock.width
                                agentName: modelData.name
                                name: modelData.title
                                agentState: modelData.agentState
                                busyLabel: modelData.busy !== "" ? list.dir.progressLabel(modelData.busy) : ""
                                errorText: modelData.actionError
                                ownerName: list.dir.isAdmin ? modelData.ownerLabel : ""
                                colourName: modelData.colour || ""
                                deviceName: modelData.deviceName
                                deviceKind: modelData.deviceKind
                                deviceReach: modelData.deviceReach
                                agentLabels: modelData.labels || []
                                selected: list.selected === modelData.name
                                onClicked: list.chosen(modelData.name)
                                onPressAndHold: list.openMenu(modelData.name, gRow, Qt.point(pressX, pressY))
                                Keys.onMenuPressed: list.openMenu(modelData.name, gRow, null)
                                TapHandler {
                                    acceptedButtons: Qt.RightButton
                                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                                    onTapped: (point) => list.openMenu(modelData.name, gRow, point.position)
                                }
                            }
                        }
                    }
                }
            }

            // ---- Not grouped section at bottom ----
            Column {
                objectName: "notGroupedSection"
                width: customCol.width
                visible: list.useCustomGroups && list.ungroupedRows.length > 0
                spacing: 2

                C.AbstractButton {
                    id: ngToggle
                    objectName: "notGroupedToggle"
                    width: parent.width
                    implicitHeight: Look.phoneRoom(Window.width) ? Look.minHit : 30
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    text: qsTr("Not grouped")
                    Accessible.role: Accessible.Heading
                    Accessible.name: qsTr("Not grouped, %1").arg(list.ungroupedRows.length)
                    onClicked: list.notGroupedClosed = !list.notGroupedClosed
                    background: Rectangle {
                        radius: Look.radiusControl
                        color: ngToggle.down ? Look.pressed : ngToggle.hovered ? Look.hover : "transparent"
                        border.width: ngToggle.visualFocus ? 2 : 0
                        border.color: Look.focusRing
                    }
                    contentItem: RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 8
                        Glyph {
                            name: list.notGroupedClosed ? "chevron-right" : "chevron-down"
                            size: 13
                            stroke: 2.1
                            color: Look.textSecondary
                        }
                        TaosText {
                            Layout.fillWidth: true
                            text: qsTr("Not grouped")
                            elide: Text.ElideRight
                            font.pixelSize: Look.small
                            font.weight: Font.DemiBold
                            color: Look.textSecondary
                        }
                        TaosText {
                            text: String(list.ungroupedRows.length)
                            tabular: true
                            font.pixelSize: Look.caption
                            color: Look.textTertiary
                        }
                    }
                }

                Column {
                    width: parent.width
                    visible: !list.notGroupedClosed
                    spacing: 2
                    Repeater {
                        model: list.ungroupedRows
                        delegate: AgentRow {
                            id: ngRow
                            required property var modelData
                            width: customCol.width
                            agentName: modelData.name
                            name: modelData.title
                            agentState: modelData.agentState
                            busyLabel: modelData.busy !== "" ? list.dir.progressLabel(modelData.busy) : ""
                            errorText: modelData.actionError
                            ownerName: list.dir.isAdmin ? modelData.ownerLabel : ""
                            colourName: modelData.colour || ""
                            deviceName: modelData.deviceName
                            deviceKind: modelData.deviceKind
                            deviceReach: modelData.deviceReach
                            agentLabels: modelData.labels || []
                            selected: list.selected === modelData.name
                            onClicked: list.chosen(modelData.name)
                            onPressAndHold: list.openMenu(modelData.name, ngRow, Qt.point(pressX, pressY))
                            Keys.onMenuPressed: list.openMenu(modelData.name, ngRow, null)
                            TapHandler {
                                acceptedButtons: Qt.RightButton
                                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                                onTapped: (point) => list.openMenu(modelData.name, ngRow, point.position)
                            }
                        }
                    }
                }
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
