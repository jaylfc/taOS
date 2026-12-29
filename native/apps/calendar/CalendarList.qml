// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The calendars, each with its colour and a switch.
ColumnLayout {
    id: root
    required property var engine
    property string prefix: "cal.calendar."
    readonly property int count: list.count
    spacing: Look.isCompact(Window.width) ? Look.space4 : Look.space1   // two switches never share a finger's reach
    Repeater {
        id: list
        model: root.engine.calendars
        delegate: RowLayout {
            id: row
            required property var item
            Layout.fillWidth: true
            spacing: Look.space2
            Rectangle { implicitWidth: 10; implicitHeight: 10; radius: 3; color: Look.hue(row.item.hue) }
            TaosText {
                Layout.fillWidth: true
                text: row.item.name
                elide: Text.ElideRight
                color: row.item.shown ? Look.text : Look.textSecondary
            }
            TaosSwitch {
                objectName: root.prefix + row.item.id
                label: qsTr("Show %1").arg(row.item.name)
                checked: row.item.shown
                onFlipped: function(on) { root.engine.setCalendarShown(row.item.id, on) }
            }
        }
    }
}
