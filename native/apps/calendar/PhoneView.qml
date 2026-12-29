// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The phone face: the month, a week strip and the picked day's list. Sheets come from below.
ColumnLayout {
    id: root
    objectName: "cal.phone"
    required property var engine
    signal openAsked(string key)
    signal newAsked()
    signal calendarsAsked()
    spacing: Look.space3

    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: Look.space3
        Layout.leftMargin: Look.space4
        Layout.rightMargin: Look.space4
        spacing: Look.space2
        TaosText {
            Layout.fillWidth: true
            text: root.engine.miniTitle
            elide: Text.ElideRight
            font.pixelSize: Look.pageTitle
            font.weight: Font.Bold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        RoundButton {
            objectName: "cal.calendars"
            size: 48
            glyph: "calendar"
            accessibleName: qsTr("Calendars")
            onClicked: root.calendarsAsked()
        }
        PillButton {
            objectName: "cal.newEvent"
            Layout.preferredHeight: 48
            variant: "primary"
            glyph: "plus"
            text: qsTr("New")
            accessibleName: qsTr("New Event")
            onClicked: root.newAsked()
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4
        Layout.rightMargin: Look.space4
        spacing: Look.space2
        RoundButton {
            objectName: "cal.nav.prev"
            size: 48
            glyph: "chevron-left"
            accessibleName: qsTr("Previous week")
            onClicked: root.engine.step(-1)
        }
        PillButton {
            objectName: "cal.nav.today"
            Layout.fillWidth: true
            Layout.preferredHeight: 48
            text: qsTr("Today")
            onClicked: root.engine.goToday()
        }
        RoundButton {
            objectName: "cal.nav.next"
            size: 48
            glyph: "chevron-right"
            accessibleName: qsTr("Next week")
            onClicked: root.engine.step(1)
        }
    }
    Row {
        id: strip
        Layout.fillWidth: true
        Layout.leftMargin: Look.space3
        Layout.rightMargin: Look.space3
        spacing: Look.space1
        Repeater {
            model: root.engine.days
            delegate: C.AbstractButton {
                id: tile
                required property var item
                objectName: "cal.strip." + item.date
                width: Math.floor((strip.width - 6 * strip.spacing) / 7)
                height: 64
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.Button
                Accessible.name: item.name
                Accessible.selected: item.selected
                Accessible.onPressAction: clicked()
                Keys.onReturnPressed: clicked()
                onClicked: root.engine.selected = item.date
                background: Rectangle {
                    radius: Look.radius12
                    color: tile.item.selected ? Look.accent : Look.surface
                    border.width: tile.visualFocus || tile.item.today ? 2 : 1
                    border.color: tile.visualFocus ? Look.focusRing : tile.item.today ? Look.accent : Look.hairline
                }
                contentItem: Column {
                    topPadding: 10
                    spacing: 4
                    TaosText {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: tile.item.weekday
                        font.pixelSize: Look.caption
                        color: tile.item.selected ? Look.accentText : Look.textSecondary
                    }
                    TaosText {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: tile.item.number
                        tabular: true
                        font.pixelSize: Look.title
                        font.weight: Font.DemiBold
                        color: tile.item.selected ? Look.accentText : Look.text
                    }
                }
            }
        }
    }
    SideLabel {
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4
        Layout.rightMargin: Look.space4
        Layout.topMargin: Look.space1
        text: root.engine.agendaTitle
    }
    ListView {
        id: list
        objectName: "cal.dayList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.leftMargin: Look.space3
        Layout.rightMargin: Look.space3
        clip: true
        spacing: Look.space2
        boundsBehavior: Flickable.StopAtBounds
        model: root.engine.agenda
        delegate: AgendaCard {
            required property var model
            item: model.item
            prefix: "cal.day."
            large: true
            width: list.width
            onClicked: root.openAsked(item.key)
        }
        EmptyState {
            objectName: "cal.phoneEmpty"
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: Look.space6 }
            visible: list.count === 0 && root.engine.loaded
            glyph: "calendar"
            title: qsTr("Nothing planned")
            detail: qsTr("Tap New to add something.")
        }
    }
}
