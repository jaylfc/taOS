// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// A room that is not built yet. It says so plainly, says what the room will do, and points at what works today.
// It never pretends: no sample data, no control that does nothing.
Page {
    id: page
    property string glyph: "info"
    property string title: ""
    property string lead: ""
    property var points: []
    property string today: ""
    property string actionText: ""
    signal action()

    ColumnLayout {
        objectName: "roomSoon"
        Layout.fillWidth: true
        Layout.maximumWidth: 720
        spacing: Look.space4
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosText { text: page.title; font.pixelSize: Look.pageTitle; font.weight: Font.DemiBold
                       Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            Chip { text: qsTr("Not built yet"); glyph: "clock"; Layout.alignment: Qt.AlignVCenter }
            Item { Layout.fillWidth: true }
        }
        TaosText { text: page.lead; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.4; font.pixelSize: Look.bodyLarge }
        GlassPanel {
            Layout.fillWidth: true
            implicitHeight: list.implicitHeight + Look.space4 * 2
            ColumnLayout {
                id: list
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space4 }
                spacing: Look.space3
                TaosText { text: qsTr("What this room will do"); font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold }
                Repeater {
                    model: page.points
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: Look.space3
                        Glyph { name: page.glyph; size: 15; stroke: 1.8; color: Look.textTertiary; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
                        TaosText { text: modelData; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosText { text: page.today; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary }
            TaosButton { visible: page.actionText !== ""; text: page.actionText; onClicked: page.action() }
        }
    }
}
