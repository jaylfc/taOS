// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// Everything that changes what the list shows: state, device, grouping and
// refresh. A popup under its button, a bottom sheet on a phone. Up and Down
// move, Return chooses, Escape closes.
C.Popup {
    id: root
    property var dir: null
    property Item anchor: null
    readonly property bool sheet: Look.phoneRoom(anchor ? anchor.Window.width : 0)
    readonly property bool filtersOn: dir.stateFilter !== "" || dir.deviceFilter !== "" || dir.labelFilter > 0
    // what the filters that are on say, for the button's name
    readonly property string summary: {
        const out = []
        if (dir.stateFilter !== "") out.push(Tone.stateLabel(dir.stateFilter))
        if (dir.deviceFilter !== "") {
            const d = devices.value.find(x => x.value === dir.deviceFilter)
            out.push(d ? d.label : dir.deviceFilter)
        }
        if (dir.labelFilter > 0) {
            const l = root.dir.allLabels.find(x => x.id === root.dir.labelFilter)
            if (l) out.push(l.text)
        }
        return out.join(", ")
    }

    StableModel { id: devices; source: root.dir.devices }

    parent: sheet ? C.Overlay.overlay : anchor
    x: sheet || !anchor ? 0 : anchor.width - width
    y: sheet ? (parent ? parent.height - height : 0) : anchor ? anchor.height + 6 : 0
    width: sheet && parent ? parent.width : 264
    height: Math.min(column.implicitHeight + 2 * padding, anchor ? anchor.Window.height - 16 : 600)
    margins: sheet ? 0 : 8
    padding: 6
    modal: sheet
    dim: sheet
    focus: true
    // the popup's parent is its button, so a press on the button toggles; the sheet's parent is the whole window
    closePolicy: C.Popup.CloseOnEscape | (sheet ? C.Popup.CloseOnPressOutside : C.Popup.CloseOnPressOutsideParent)
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast } }

    function choices() {
        const out = []
        const walk = (item) => {
            if (!item.visible) return
            if (item instanceof MenuChoice) out.push(item)
            else for (const c of item.children) walk(c)
        }
        walk(column)
        return out
    }
    function step(delta) {
        const all = choices()
        let at = all.findIndex(c => c.activeFocus)
        at = at < 0 ? 0 : (at + delta + all.length) % all.length
        all[at].forceActiveFocus(Qt.TabFocusReason)
        flick.reveal(all[at])
    }
    function pick(change) { change(); root.close() }

    onOpened: { flick.contentY = 0; all.forceActiveFocus(Qt.PopupFocusReason) }
    onClosed: if (anchor && anchor.visible) anchor.forceActiveFocus(Qt.PopupFocusReason)

    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: Look.radiusCard
        color: Look.raised
        border.width: 1
        border.color: Look.hairline
    }
    component Line: Item {
        width: column.width
        height: 11
        Rectangle { anchors.centerIn: parent; width: parent.width - 16; height: 1; color: Look.hairline }
    }

    contentItem: Flickable {
        id: flick
        clip: true
        contentWidth: width
        contentHeight: column.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        C.ScrollBar.vertical: TaosScrollBar { interactive: !root.sheet }
        function reveal(item) {
            const top = item.mapToItem(column, 0, 0).y
            if (top < contentY) contentY = top
            else if (top + item.height > contentY + height) contentY = top + item.height - height
        }
        Column {
            id: column
            objectName: "filterMenu"
            width: flick.width
            Accessible.role: Accessible.PopupMenu
            Accessible.name: qsTr("Filter and view")
            Keys.onUpPressed: root.step(-1)
            Keys.onDownPressed: root.step(1)

            MenuChoice {
                id: all
                objectName: "stateAll"
                width: parent.width
                label: qsTr("All")
                countText: String(root.dir.totalCount)
                on: root.dir.stateFilter === ""
                onClicked: root.pick(() => root.dir.stateFilter = "")
            }
            Repeater {
                model: ["running", "online", "idle", "offline", "paused", "stopped", "error"]
                delegate: MenuChoice {
                    required property string modelData
                    objectName: "state_" + modelData
                    width: column.width
                    visible: (["running", "paused", "stopped", "error"].indexOf(modelData) >= 0)
                             || (root.dir.stateCounts[modelData] || 0) > 0
                             || root.dir.stateFilter === modelData
                    label: Tone.stateLabel(modelData)
                    countText: String(root.dir.stateCounts[modelData] || 0)
                    on: root.dir.stateFilter === modelData
                    onClicked: root.pick(() => root.dir.stateFilter = modelData)
                }
            }
            Column {
                objectName: "deviceFilter"
                width: parent.width
                visible: devices.value.length > 1 || root.dir.deviceFilter !== ""
                Accessible.role: Accessible.Grouping
                Accessible.name: qsTr("Filter by device")
                Line {}
                MenuChoice {
                    objectName: "device_all"
                    width: parent.width
                    label: qsTr("All devices")
                    on: root.dir.deviceFilter === ""
                    onClicked: root.pick(() => root.dir.deviceFilter = "")
                }
                Repeater {
                    model: devices.value
                    delegate: MenuChoice {
                        required property var modelData
                        objectName: "device_" + modelData.value
                        width: column.width
                        label: modelData.reach === "offline" ? qsTr("%1 (offline)").arg(modelData.label) : modelData.label
                        countText: String(modelData.count)
                        on: root.dir.deviceFilter === modelData.value
                        onClicked: root.pick(() => root.dir.deviceFilter = modelData.value)
                    }
                }
            }
            Column {
                objectName: "labelFilter"
                width: parent.width
                visible: root.dir.allLabels.length > 0 || root.dir.labelFilter > 0
                Accessible.role: Accessible.Grouping
                Accessible.name: qsTr("Filter by label")
                Line {}
                MenuChoice {
                    objectName: "label_all"
                    width: parent.width
                    label: qsTr("All labels")
                    on: root.dir.labelFilter === 0
                    onClicked: root.pick(() => root.dir.labelFilter = 0)
                }
                Repeater {
                    model: root.dir.allLabels
                    delegate: MenuChoice {
                        required property var modelData
                        objectName: "labelFilter_" + modelData.text
                        width: column.width
                        label: modelData.text
                        on: root.dir.labelFilter === modelData.id
                        onClicked: root.pick(() => root.dir.labelFilter = modelData.id)
                    }
                }
            }
            Line {}
            MenuChoice {
                objectName: "groupToggle"
                width: parent.width
                visible: devices.value.length > 1 || root.dir.groupByDevice
                label: qsTr("Group by device")
                on: root.dir.groupByDevice
                onClicked: root.pick(() => root.dir.groupByDevice = !root.dir.groupByDevice)
            }
            MenuChoice {
                objectName: "refreshButton"
                width: parent.width
                choice: false
                glyph: "refresh"
                label: qsTr("Refresh")
                onClicked: root.pick(() => root.dir.refresh())
            }
            MenuChoice {
                objectName: "clearFilters"
                width: parent.width
                visible: root.filtersOn
                choice: false
                glyph: "x"
                label: qsTr("Clear filters")
                onClicked: root.pick(() => root.dir.clearFilters())
            }
        }
    }
}
