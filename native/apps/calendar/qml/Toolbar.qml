// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Top toolbar: Month/Year, Today, View Switcher, New Event
Item {
    id: root
    property CalendarEngine eng
    property TaosWindow win
    property string viewMode: "week" // "day" | "week" | "month"

    signal viewModeChanged(string mode)
    signal newEvent()
    signal goToday()
    signal goPrev()
    signal goNext()

    implicitHeight: win.phone ? 56 : 64
    Layout.fillWidth: true

    Rectangle {
        anchors.fill: parent
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: win.phone ? 12 : 16
        anchors.rightMargin: win.phone ? 12 : 16
        spacing: 8

        // Previous
        TaosButton {
            id: prevBtn
            objectName: "prevBtn"
            glyph: "chevron-left"
            compact: win.phone
            accessibleName: qsTr("Previous")
            Accessible.role: Accessible.Button
            onClicked: goPrev()
            ToolTip.text: qsTr("Previous")
        }

        // Month/Year title
        TaosText {
            id: titleText
            objectName: "titleText"
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            font.pixelSize: win.phone ? Look.heading - 2 : Look.heading
            font.weight: Font.DemiBold
            color: Look.text
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        // Next
        TaosButton {
            id: nextBtn
            objectName: "nextBtn"
            glyph: "chevron-right"
            compact: win.phone
            accessibleName: qsTr("Next")
            Accessible.role: Accessible.Button
            onClicked: goNext()
            ToolTip.text: qsTr("Next")
        }

        Item { Layout.fillWidth: true }

        // Today button
        TaosButton {
            id: todayBtn
            objectName: "todayBtn"
            text: qsTr("Today")
            compact: win.phone
            variant: "ghost"
            accessibleName: qsTr("Go to today")
            Accessible.role: Accessible.Button
            onClicked: goToday()
            visible: !win.phone
        }

        // View switcher (segmented control)
        SegmentedControl {
            id: viewSwitcher
            objectName: "viewSwitcher"
            Layout.preferredWidth: win.phone ? 180 : 220
            currentIndex: viewMode === "day" ? 0 : viewMode === "week" ? 1 : 2
            onCurrentIndexChanged: {
                const modes = ["day", "week", "month"]
                viewMode = modes[currentIndex]
                viewModeChanged(viewMode)
            }
            accessibleName: qsTr("View mode")
            Accessible.role: Accessible.TabBar

            SegmentedButton {
                text: qsTr("Day")
                accessibleName: qsTr("Day view")
            }
            SegmentedButton {
                text: qsTr("Week")
                accessibleName: qsTr("Week view")
            }
            SegmentedButton {
                text: qsTr("Month")
                accessibleName: qsTr("Month view")
            }
        }

        // New Event button
        TaosButton {
            id: newEventBtn
            objectName: "newEventBtn"
            text: qsTr("New Event")
            glyph: "plus"
            variant: "primary"
            compact: win.phone
            accessibleName: qsTr("Create new event")
            Accessible.role: Accessible.Button
            onClicked: newEvent()
        }
    }
}
