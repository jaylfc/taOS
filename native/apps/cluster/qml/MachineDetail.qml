// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Machine detail: read-only facts about one machine, in words.
ColumnLayout {
    id: root
    property var engine
    property string machineName: ""
    signal back()
    Layout.fillWidth: true
    Layout.fillHeight: true
    spacing: Look.space4

    readonly var machine: engine === null ? {} : engine.machine(machineName)

    Rectangle {
        Layout.fillWidth: true
        radius: Look.radiusCard
        color: Look.card
        border.width: 1
        border.color: Look.hairline
        ColumnLayout { anchors { fill: parent; margins: 16 }; spacing: Look.space3
            RowLayout {
                TaosText { text: qsTr("Machine"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary; Layout.alignment: Qt.AlignVCenter }
                Item { Layout.fillWidth: true }
                Chip { text: machine.online === true ? qsTr("Online") : qsTr("Offline"); tone: machine.online === true ? "success" : "danger" }
            }
            RowLayout {
                TaosText { text: qsTr("Name"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary }
                Item { Layout.fillWidth: true }
                TaosText { text: machine.name; font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold; elide: Text.ElideRight }
            }
            RowLayout {
                TaosText { text: qsTr("Status"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary }
                Item { Layout.fillWidth: true }
                TaosText { text: machine.status; font.pixelSize: Look.body; color: machine.online === true ? Look.success : Look.danger }
            }
            RowLayout {
                TaosText { text: qsTr("Kind"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary }
                Item { Layout.fillWidth: true }
                TaosText { text: machine.kind; font.pixelSize: Look.body }
            }
            RowLayout {
                TaosText { text: qsTr("Address"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary }
                Item { Layout.fillWidth: true }
                TaosText { text: machine.url; font.pixelSize: Look.body; font.family: Look.monoFamily; elide: Text.ElideRight }
            }
            RowLayout {
                TaosText { text: qsTr("Tier"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary }
                Item { Layout.fillWidth: true }
                TaosText { text: machine.tier; font.pixelSize: Look.body }
            }
            RowLayout {
                TaosText { text: qsTr("Last heartbeat"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary }
                Item { Layout.fillWidth: true }
                TaosText { text: machine.asOf !== "" ? machine.asOf : qsTr("never"); font.pixelSize: Look.body }
            }
            RowLayout {
                TaosText { text: qsTr("Limited view"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textTertiary }
                Item { Layout.fillWidth: true }
                TaosText { text: machine.limited === true ? qsTr("Yes") : qsTr("No"); font.pixelSize: Look.body; color: machine.limited === true ? Look.warning : Look.textSecondary }
            }
        }
    }

    TaosButton {
        Layout.alignment: Qt.AlignLeft
        text: qsTr("‹ Back"); accessibleName: qsTr("Back"); onClicked: root.back()
    }
}
