// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The filters of the board: who holds it, labels, priority. Toggles apply at once; "Clear" puts everything back.
ColumnLayout {
    id: root
    required property var engine
    spacing: 12
    objectName: "filterPanel"

    component Pick: C.AbstractButton {
        id: pick
        property bool on: false
        property string label: ""
        property string note: ""
        readonly property bool compactWindow: Look.phoneRoom(Window.width)
        readonly property real padX: compactWindow ? Math.max(0, (Look.minHit - (row.implicitWidth + 20)) / 2) : 0
        readonly property real padY: compactWindow ? (Look.minHit - 28) / 2 : 0
        topInset: padY; bottomInset: padY; leftInset: padX; rightInset: padX
        // the text keeps clear of the chip's round ends
        topPadding: padY; bottomPadding: padY; leftPadding: padX + 10; rightPadding: padX + 10
        implicitHeight: 28 + 2 * padY
        implicitWidth: row.implicitWidth + 20 + 2 * padX
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.role: Accessible.CheckBox
        Accessible.name: label
        Accessible.checked: on
        background: Rectangle {
            radius: height / 2
            color: pick.on ? Look.tint(Look.accent, 0.18) : pick.hovered ? Look.hover : Look.field
            border.width: pick.visualFocus ? 2 : 1
            border.color: pick.visualFocus ? Look.focusRing : pick.on ? Look.tint(Look.accent, 0.5) : Look.hairline
        }
        contentItem: RowLayout {
            id: row
            spacing: 5
            Glyph { visible: pick.on; name: "check"; size: 11; stroke: 2.6; color: Look.accent }
            TaosText { text: pick.label; font.pixelSize: Look.small; font.weight: Font.Medium; color: pick.on ? Look.text : Look.textSecondary }
            TaosText { visible: pick.note !== ""; text: pick.note; font.pixelSize: Look.caption; color: Look.textTertiary }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        TaosText { text: qsTr("Filters"); font.pixelSize: Look.bodyMedium; font.weight: Font.DemiBold; Layout.fillWidth: true }
        TaosButton { objectName: "clearFilters"; text: qsTr("Clear"); variant: "ghost"; compact: true; enabled: root.engine.activeFilterCount > 0
                     onClicked: root.engine.clearFilters() }
    }
    TaosText { text: qsTr("Held by"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold
               visible: root.engine.assigneeChoices.length > 0 }
    Flow {
        Layout.fillWidth: true
        spacing: 6
        visible: root.engine.assigneeChoices.length > 0
        Repeater {
            model: root.engine.assigneeChoices
            delegate: Pick {
                required property var modelData
                label: modelData.id === root.engine.currentUserId ? qsTr("You") : modelData.id
                note: modelData.count
                on: root.engine.filterAssignees.indexOf(modelData.id) >= 0
                onClicked: root.engine.toggleAssignee(modelData.id)
            }
        }
    }
    TaosText { text: qsTr("Priority"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold }
    Flow {
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: [{p: 3, t: qsTr("Urgent")}, {p: 2, t: qsTr("High")}, {p: 1, t: qsTr("Medium")}, {p: 0, t: qsTr("Normal")}]
            delegate: Pick {
                required property var modelData
                label: modelData.t
                on: root.engine.filterPriorities.indexOf(modelData.p) >= 0
                onClicked: root.engine.togglePriority(modelData.p)
            }
        }
    }
    TaosText { text: qsTr("Labels"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold
               visible: root.engine.labelChoices.length > 0 }
    Flow {
        Layout.fillWidth: true
        spacing: 6
        visible: root.engine.labelChoices.length > 0
        Repeater {
            model: root.engine.labelChoices
            delegate: Pick {
                required property var modelData
                label: modelData.id
                note: modelData.count
                on: root.engine.filterLabels.indexOf(modelData.id) >= 0
                onClicked: root.engine.toggleLabel(modelData.id)
            }
        }
    }
    Pick {
        objectName: "hideFinished"
        label: qsTr("Hide finished")
        on: root.engine.hideFinished
        onClicked: root.engine.toggleHideFinished()
        Layout.fillWidth: true
    }
}
