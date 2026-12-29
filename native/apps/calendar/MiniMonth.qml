// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Style 1.0

// A small month: the sidebar's, and the date picker of the forms. `days` is a model or a list of 42
// {date, number, inMonth, today, selected, name}.
Column {
    id: root
    property var days
    property var weekdays: []
    property string cellPrefix: "cal.mini."
    property real cell: Math.floor(width / 7)
    property real tall: Math.min(28, cell)     // a finger needs more than a pointer
    signal picked(string date)
    spacing: Look.space1

    Row {
        Repeater {
            model: root.weekdays
            delegate: TaosText {
                required property string modelData
                width: root.cell
                horizontalAlignment: Text.AlignHCenter
                text: modelData
                font.pixelSize: Look.caption
                color: Look.textTertiary
            }
        }
    }
    Grid {
        columns: 7
        rowSpacing: 2
        Repeater {
            model: root.days
            delegate: Item {
                id: day
                required property var modelData
                required property int index
                readonly property var info: modelData.date !== undefined ? modelData : modelData.item
                objectName: root.cellPrefix + info.date
                width: root.cell
                height: root.tall
                activeFocusOnTab: info.selected === true
                Accessible.role: Accessible.Button
                Accessible.name: info.name
                Accessible.onPressAction: root.picked(info.date)
                Keys.onReturnPressed: root.picked(info.date)
                Keys.onSpacePressed: root.picked(info.date)
                Keys.onLeftPressed: nextItemInFocusChain(false).forceActiveFocus(Qt.TabFocusReason)
                Keys.onRightPressed: nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
                Rectangle {
                    anchors.centerIn: parent
                    width: Math.min(26, root.cell); height: width; radius: width / 2
                    color: day.info.today ? Look.accent : day.info.selected ? Look.selection : hover.hovered ? Look.hover : "transparent"
                    border.width: day.activeFocus || day.info.next === true || (day.info.selected && !day.info.today) ? 1 : 0
                    border.color: day.info.next === true && !day.activeFocus ? Look.textSecondary : Look.focusRing
                }
                TaosText {
                    anchors.centerIn: parent
                    text: day.info.number
                    tabular: true
                    font.pixelSize: Look.small
                    font.weight: day.info.today ? Font.DemiBold : Font.Normal
                    color: day.info.today ? Look.accentText : day.info.inMonth ? Look.text : Look.textTertiary
                }
                HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: root.picked(day.info.date) }
            }
        }
    }
}
