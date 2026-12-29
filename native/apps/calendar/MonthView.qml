// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// Six weeks. A cell shows what fits and says how many more there are.
Item {
    id: root
    required property var engine
    signal openAsked(string key, Item item)
    signal newAsked(string date)

    readonly property real cellWidth: Math.floor(width / 7)
    readonly property real cellHeight: Math.floor((height - 28) / 6)

    Row {
        id: heads
        height: 28
        Repeater {
            model: 7
            delegate: TaosText {
                required property int index
                width: root.cellWidth
                height: heads.height
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: Qt.locale().dayName((Qt.locale().firstDayOfWeek + index) % 7, Locale.ShortFormat)
                font.pixelSize: Look.caption
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }
        }
    }
    Grid {
        anchors.top: heads.bottom
        columns: 7
        Repeater {
            model: root.engine.month
            delegate: Item {
                id: cell
                required property var item
                objectName: "cal.month." + item.date
                width: root.cellWidth
                height: root.cellHeight
                readonly property var events: item.events
                readonly property int room: Math.max(0, Math.floor((height - 34) / 22))
                readonly property int shown: events.length <= room ? events.length : Math.max(0, room - 1)
                activeFocusOnTab: item.inMonth
                Accessible.role: Accessible.Cell
                Accessible.name: item.name + ", " + qsTr("%n event(s)", "", events.length)
                Keys.onReturnPressed: openDay()
                function openDay() {
                    root.engine.selected = item.date
                    root.engine.view = "day"
                }
                Rectangle {
                    anchors.fill: parent
                    color: cell.item.inMonth ? "transparent" : Look.disabledFill
                    border.width: cell.activeFocus ? 2 : 0
                    border.color: Look.focusRing
                }
                Rectangle { width: parent.width; height: 1; color: Look.hairline }
                Rectangle { width: 1; height: parent.height; color: Look.hairline }
                TapHandler {
                    onTapped: root.engine.selected = cell.item.date
                    onDoubleTapped: root.newAsked(cell.item.date)
                }
                Rectangle {
                    x: 6; y: 4
                    width: 24; height: 24; radius: 12
                    color: cell.item.today ? Look.accent : cell.item.selected ? Look.selection : "transparent"
                    TaosText {
                        anchors.centerIn: parent
                        text: cell.item.number
                        tabular: true
                        font.pixelSize: Look.small
                        font.weight: Font.DemiBold
                        color: cell.item.today ? Look.accentText : cell.item.inMonth ? Look.text : Look.textTertiary
                    }
                }
                Column {
                    x: 3; y: 32
                    width: parent.width - 6
                    Repeater {
                        model: cell.events.slice(0, cell.shown)
                        delegate: EventChip {
                            required property var modelData
                            objectName: "cal.chip." + modelData.key
                            width: parent.width
                            height: 22
                            event: modelData
                            filled: modelData.allDay === true
                            onClicked: root.openAsked(modelData.key, this)
                        }
                    }
                    TaosText {
                        objectName: "cal.more." + cell.item.date
                        visible: cell.events.length > cell.shown
                        width: parent.width
                        height: 22
                        leftPadding: 5
                        verticalAlignment: Text.AlignVCenter
                        text: qsTr("%1 more").arg(cell.events.length - cell.shown)
                        font.pixelSize: Look.caption
                        font.weight: Font.DemiBold
                        color: Look.textSecondary
                        Accessible.ignored: false
                        Accessible.role: Accessible.Link
                        Accessible.name: text + ", " + cell.item.name
                        Accessible.onPressAction: cell.openDay()
                        TapHandler { onTapped: cell.openDay() }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                    }
                }
            }
        }
    }
}
