// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Month and year, Today and back and forward; Day, Week, Month; New Event.
Rectangle {
    id: root
    required property var engine
    property bool listCalendars: false    // the sidebar is away: its switches are behind a button
    signal newAsked()
    signal calendarsAsked()

    implicitHeight: 56
    color: Look.surface
    readonly property string unit: engine.view === "day" ? qsTr("day") : engine.view === "month" ? qsTr("month") : qsTr("week")

    Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Look.hairline }

    RowLayout {
        anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: Look.space4 }
        width: Math.max(0, views.x - Look.space4 - Look.space3)
        spacing: Look.space2
        TaosText {
            objectName: "cal.title"
            Layout.maximumWidth: parent.width - 156
            text: root.engine.title
            elide: Text.ElideRight
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        Item { implicitWidth: Look.space1 }
        RoundButton {
            objectName: "cal.nav.prev"
            size: 32
            glyph: "chevron-left"
            accessibleName: qsTr("Previous %1").arg(root.unit)
            onClicked: root.engine.step(-1)
        }
        PillButton {
            objectName: "cal.nav.today"
            text: qsTr("Today")
            onClicked: root.engine.goToday()
        }
        RoundButton {
            objectName: "cal.nav.next"
            size: 32
            glyph: "chevron-right"
            accessibleName: qsTr("Next %1").arg(root.unit)
            onClicked: root.engine.step(1)
        }
        RoundButton {
            objectName: "cal.calendars"
            visible: root.listCalendars
            size: 32
            glyph: "calendar"
            accessibleName: qsTr("Calendars")
            onClicked: root.calendarsAsked()
        }
        Item { Layout.fillWidth: true }
    }
    Segmented {
        id: views
        anchors.centerIn: parent
        pill: true
        held: true
        accessibleName: qsTr("View")
        currentId: root.engine.view
        model: [
            { id: "day", text: qsTr("Day"), objectName: "cal.view.day" },
            { id: "week", text: qsTr("Week"), objectName: "cal.view.week" },
            { id: "month", text: qsTr("Month"), objectName: "cal.view.month" }
        ]
        onActivated: function(id) { root.engine.view = id }
    }
    PillButton {
        objectName: "cal.newEvent"
        anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: Look.space4 }
        variant: "primary"
        big: true
        glyph: "plus"
        text: qsTr("New Event")
        onClicked: root.newAsked()
    }
}
