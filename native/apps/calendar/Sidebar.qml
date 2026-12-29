// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The small month, the calendars with their switches, and what is on tomorrow (or the picked day).
Rectangle {
    id: root
    required property var engine
    signal eventAsked(string key, Item item)
    color: Look.surface

    Flickable {
        id: flick
        anchors { fill: parent; margins: Look.space4 }
        contentHeight: column.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        C.ScrollBar.vertical: TaosScrollBar {}

        ColumnLayout {
            id: column
            width: flick.width
            spacing: Look.space3

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: mini.implicitHeight + 2 * Look.space3
                radius: Look.radiusCard
                color: Look.ground
                border.width: 1
                border.color: Look.hairline
                Column {
                    id: mini
                    x: Look.space2; y: Look.space3
                    width: parent.width - 2 * Look.space2
                    spacing: Look.space2
                    TaosText {
                        x: Look.space1
                        text: root.engine.miniTitle
                        font.pixelSize: Look.line
                        font.weight: Font.DemiBold
                    }
                    MiniMonth {
                        width: parent.width
                        days: root.engine.mini
                        weekdays: root.engine.weekdays
                        onPicked: function(date) { root.engine.selected = date }
                    }
                }
            }

            SideLabel {
                Layout.topMargin: Look.space2
                visible: calendarList.count > 0
                text: qsTr("Calendars")
            }
            CalendarList {
                id: calendarList
                Layout.fillWidth: true
                engine: root.engine
            }

            Rectangle { Layout.fillWidth: true; Layout.topMargin: Look.space2; implicitHeight: 1; color: Look.hairline }
            SideLabel {
                Layout.fillWidth: true
                text: root.engine.agendaTitle
            }
            Repeater {
                id: agendaList
                model: root.engine.agenda
                delegate: AgendaCard {
                    id: card
                    Layout.fillWidth: true
                    onClicked: root.eventAsked(item.key, card)
                }
            }
            TaosText {
                Layout.fillWidth: true
                visible: agendaList.count === 0
                text: qsTr("Nothing planned")
                color: Look.textSecondary
                font.pixelSize: Look.small
            }
        }
    }
}
