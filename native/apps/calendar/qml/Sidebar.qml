// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Left sidebar: Mini month, Calendars list, Tomorrow Agenda
Item {
    id: root
    property CalendarEngine eng

    signal calendarToggled()
    signal createCalendar()

    implicitWidth: 320
    Layout.fillHeight: true

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 16

        // Mini Month
        MiniMonth {
            id: miniMonth
            Layout.fillWidth: true
            eng: eng
            onDateClicked: {
                eng.viewMode = 0
                eng.setViewRange(startOfDay(date), endOfDay(date))
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

        // Calendars list
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TaosText {
                    text: qsTr("Calendars")
                    font.pixelSize: Look.caption
                    font.weight: Font.DemiBold
                    color: Look.textTertiary
                    Accessible.role: Accessible.Heading
                }
                Item { Layout.fillWidth: true }
                TaosButton {
                    glyph: "plus"
                    compact: true
                    variant: "ghost"
                    accessibleName: qsTr("Add calendar")
                    onClicked: createCalendar()
                }
            }

            ListView {
                id: calList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: eng.calendars
                delegate: CalendarRow {
                    required property variant modelData
                    width: calList.width
                    onToggled: calendarToggled()
                }
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

        // Tomorrow Agenda
        TomorrowAgenda {
            id: tomorrowAgenda
            Layout.fillWidth: true
            Layout.fillHeight: true
            eng: eng
        }
    }
}

// Mini Month Calendar
Item {
    id: miniMonthRoot
    property CalendarEngine eng
    property QDateTime selectedDate: eng ? eng.viewStart : QDateTime.currentDateTime()

    signal dateClicked(QDateTime date)

    implicitHeight: 260
    Layout.fillWidth: true

    Column {
        anchors.fill: parent
        spacing: 8

        // Month header with prev/next
        Row {
            anchors.fill: parent
            spacing: 8
            TaosButton {
                glyph: "chevron-left"
                compact: true
                variant: "ghost"
                accessibleName: qsTr("Previous month")
                onClicked: {
                    selectedDate = selectedDate.addMonths(-1)
                    updateGrid()
                }
            }
            TaosText {
                id: monthLabel
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignHCenter
                Layout.fillWidth: true
                font.pixelSize: Look.small
                font.weight: Font.Medium
                color: Look.text
            }
            TaosButton {
                glyph: "chevron-right"
                compact: true
                variant: "ghost"
                accessibleName: qsTr("Next month")
                onClicked: {
                    selectedDate = selectedDate.addMonths(1)
                    updateGrid()
                }
            }
        }

        // Weekday headers
        Row {
            id: weekdayRow
            anchors.fill: parent
            spacing: 0
            Repeater {
                model: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                delegate: TaosText {
                    width: parent.width / 7
                    height: 24
                    text: modelData
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    font.pixelSize: Look.caption
                    color: Look.textTertiary
                }
            }
        }

        // Day grid
        Grid {
            id: dayGrid
            anchors.fill: parent
            columns: 7
            rows: 6
            spacing: 2
            property var days: []

            function updateGrid() {
                const firstDay = new Date(selectedDate.toString("yyyy-MM-01"))
                const year = firstDay.getFullYear()
                const month = firstDay.getMonth()
                const firstDow = (firstDay.getDay() + 6) % 7 // Monday = 0
                const daysInMonth = new Date(year, month + 1, 0).getDate()
                const prevDays = new Date(year, month, 0).getDate()

                const days = []
                // Previous month days
                for (let i = firstDow - 1; i >= 0; i--) {
                    const d = new Date(year, month, -i)
                    days.push({ day: d.getDate(), current: false, date: d })
                }
                // Current month days
                for (let d = 1; d <= daysInMonth; d++) {
                    const date = new Date(year, month, d)
                    days.push({ day: d, current: true, date: date })
                }
                // Next month days
                const totalCells = 42
                const nextStart = days.length
                for (let d = 1; days.length < totalCells; d++) {
                    const date = new Date(year, month + 1, d)
                    days.push({ day: d, current: false, date: date })
                }
                dayGrid.days = days
            }

            Component.onCompleted: updateGrid()
            onSelectedDateChanged: {
                monthLabel.text = selectedDate.toString("MMMM yyyy")
                updateGrid()
            }

            Repeater {
                model: dayGrid.days
                delegate: MiniDay {
                    required property var modelData
                    width: dayGrid.width / 7
                    height: dayGrid.height / 6
                    onClicked: dateClicked(QDateTime(modelData.date))
                }
            }
        }
    }
}

// Single day in mini month
Item {
    id: miniDayRoot
    property var modelData

    signal clicked(QDateTime date)

    Rectangle {
        anchors.fill: parent
        anchors.margins: 1
        radius: 4
        color: modelData.current
            ? (modelData.date.toString("yyyy-MM-dd") === selectedDate.toString("yyyy-MM-dd") ? Look.selection : "transparent")
            : "transparent"
        border.width: modelData.date.toString("yyyy-MM-dd") === new Date().toISOString().split("T")[0] ? 1 : 0
        border.color: Look.accent
    }
    TaosText {
        anchors.centerIn: parent
        text: modelData.day
        font.pixelSize: Look.small
        color: modelData.current ? Look.text : Look.textTertiary
    }
    MouseArea {
        anchors.fill: parent
        onClicked: clicked(QDateTime(modelData.date))
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
    }
    Accessible.role: Accessible.Button
    Accessible.name: modelData.date.toString("MMMM d, yyyy")
    Accessible.onPressAction: clicked(QDateTime(modelData.date))
}

// Calendar row in sidebar
Item {
    id: calRowRoot
    property variant modelData

    signal toggled()

    implicitHeight: 28
    Layout.fillWidth: true

    Row {
        anchors.fill: parent
        spacing: 8

        // Color indicator
        Rectangle {
            id: colorRect
            width: 12
            height: 12
            radius: 6
            color: modelData.color || Look.accent
        }

        // Checkbox for visibility
        TaosCheck {
            id: visibleCheck
            checked: modelData.visible !== false
            onToggled: toggled()
        }

        // Name
        TaosText {
            id: nameText
            text: modelData.name || qsTr("Unnamed")
            font.pixelSize: Look.body
            color: Look.text
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }
    Accessible.role: Accessible.CheckBox
    Accessible.name: modelData.name || qsTr("Unnamed")
    Accessible.checked: modelData.visible !== false
}

// Tomorrow Agenda
Item {
    id: tomorrowAgendaRoot
    property CalendarEngine eng

    implicitHeight: 180
    Layout.fillWidth: true

    Column {
        anchors.fill: parent
        spacing: 8

        TaosText {
            text: qsTr("Tomorrow")
            font.pixelSize: Look.caption
            font.weight: Font.DemiBold
            color: Look.textTertiary
            Accessible.role: Accessible.Heading
        }

        ListView {
            anchors.fill: parent
            clip: true
            model: tomorrowModel
            delegate: AgendaEventItem {
                required property variant modelData
                width: parent.width
            }
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        }
    }

    property var tomorrowModel: (function() {
        if (!eng) return []
        const tomorrow = new Date()
        tomorrow.setDate(tomorrow.getDate() + 1)
        const start = new Date(tomorrow.getFullYear(), tomorrow.getMonth(), tomorrow.getDate())
        const end = new Date(start.getTime() + 86400000)
        const events = []
        for (const ev of eng.events) {
            const evStart = new Date(ev.start)
            const evEnd = new Date(ev.end)
            if (evStart < end && evEnd > start) {
                events.push(ev)
            }
        }
        events.sort((a, b) => new Date(a.start) - new Date(b.start))
        return events
    })()
}

// Agenda event item
Item {
    id: agendaItemRoot
    property variant modelData

    implicitHeight: 48
    Layout.fillWidth: true

    Row {
        anchors.fill: parent
        anchors.margins: 8
        spacing: 10

        // Time
        Column {
            spacing: 2
            TaosText {
                text: formatTime(modelData.start)
                font.pixelSize: Look.small
                font.weight: Font.Medium
                color: Look.text
            }
            TaosText {
                visible: !modelData.allDay
                text: qsTr("%1 – %2").arg(formatTime(modelData.start), formatTime(modelData.end))
                font.pixelSize: Look.caption
                color: Look.textSecondary
            }
        }

        // Event details
        Column {
            spacing: 2
            TaosText {
                text: modelData.title
                font.pixelSize: Look.body
                color: Look.text
                elide: Text.ElideRight
            }
            TaosText {
                visible: modelData.location
                text: modelData.location
                font.pixelSize: Look.caption
                color: Look.textTertiary
            }
        }
    }

    Accessible.role: Accessible.ListItem
    Accessible.name: qsTr("%1, %2").arg(modelData.title, formatTime(modelData.start))

    function formatTime(dt) {
        const d = new Date(dt)
        return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    }
}
