// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import Taos.Calendar 1.0

// Mobile layout: 7-day Week Strip + Day Agenda + bottom Event Detail Sheet
Item {
    id: root
    property CalendarEngine eng
    property TaosWindow win

    signal eventClicked(variant event)
    signal createEventAt(QDateTime dateTime)

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Top bar
        PhoneTopBar {
            id: topBar
            Layout.fillWidth: true
            eng: eng
            win: win
            onGoToday: eng.goToday()
            onGoPrev: eng.goPrev()
            onGoNext: eng.goNext()
            onNewEvent: eventSheet.openForNew(eng.viewStart)
            onViewModeChanged: eng.viewMode = (mode === "day" ? 0 : mode === "week" ? 1 : 2)
        }

        // Week Strip (always visible)
        WeekStrip {
            id: weekStrip
            Layout.fillWidth: true
            Layout.preferredHeight: 80
            eng: eng
            onDaySelected: {
                eng.viewMode = 0
                eng.setViewRange(startOfDay(date), endOfDay(date))
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

        // Day Agenda / Week Grid
        StackView {
            id: contentView
            Layout.fillWidth: true
            Layout.fillHeight: true
            initialItem: dayAgenda
        }

        Component {
            id: dayAgenda
            DayAgenda {
                anchors.fill: parent
                eng: eng
                onEventClicked: eventSheet.openForEvent(event)
                onCreateEventAt: eventSheet.openForNew(dateTime)
            }
        }

        Component {
            id: weekGridView
            WeekGrid {
                anchors.fill: parent
                eng: eng
                win: win
                onEventClicked: eventSheet.openForEvent(event)
                onEventDragStart: dragHandler.startDrag(event)
                onEventResizeStart: dragHandler.startResize(event)
                onCreateEventAt: eventSheet.openForNew(dateTime)
            }
        }

        Connections {
            target: eng
            function onViewModeChanged() {
                if (eng.viewMode === 0) contentView.replace(dayAgenda)
                else contentView.replace(weekGridView)
            }
            Component.onCompleted: {
                if (eng.viewMode === 0) contentView.replace(dayAgenda)
                else contentView.replace(weekGridView)
            }
        }
    }

    // Event Sheet (bottom sheet)
    EventSheet {
        id: eventSheet
        eng: eng
        win: win
        onEventSaved: eng.createEvent(eventData)
        onEventDeleted: eng.deleteEvent(eventId)
        onMoveToNextWeek: eng.moveEventNextWeek(eventId)
        onEmailAttendees: eng.emailAttendees(event)
    }

    DragHandler {
        id: dragHandler
        eng: eng
        win: win
    }
}

// Phone top bar
Item {
    id: phoneTopBarRoot
    property CalendarEngine eng
    property TaosWindow win

    signal goToday()
    signal goPrev()
    signal goNext()
    signal newEvent()
    signal viewModeChanged(string mode)

    implicitHeight: 56
    Layout.fillWidth: true

    Rectangle {
        anchors.fill: parent
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        TaosButton {
            glyph: "chevron-left"
            compact: true
            variant: "ghost"
            accessibleName: qsTr("Previous")
            onClicked: goPrev()
        }

        TaosText {
            id: titleText
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            font.pixelSize: Look.heading - 4
            font.weight: Font.DemiBold
            color: Look.text
            Accessible.role: Accessible.Heading
        }

        TaosButton {
            glyph: "chevron-right"
            compact: true
            variant: "ghost"
            accessibleName: qsTr("Next")
            onClicked: goNext()
        }
    }

    // View mode pills
    Row {
        id: viewPills
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 8 }
        spacing: 4

        ViewPill {
            text: qsTr("Day")
            checked: eng.viewMode === 0
            onClicked: viewModeChanged("day")
        }
        ViewPill {
            text: qsTr("Week")
            checked: eng.viewMode === 1
            onClicked: viewModeChanged("week")
        }
        ViewPill {
            text: qsTr("Month")
            checked: eng.viewMode === 2
            onClicked: viewModeChanged("month")
        }
    }

    // Today button
    TaosButton {
        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
        text: qsTr("Today")
        compact: true
        variant: "ghost"
        accessibleName: qsTr("Go to today")
        onClicked: goToday()
    }
}

// View mode pill
Item {
    id: viewPillRoot
    property string text
    property bool checked
    signal clicked()

    implicitWidth: label.implicitWidth + 16
    implicitHeight: 28

    Rectangle {
        anchors.fill: parent
        radius: 14
        color: checked ? Look.selection : "transparent"
        border.width: checked ? 0 : 1
        border.color: Look.hairline
    }
    TaosText {
        id: label
        anchors.centerIn: parent
        text: viewPillRoot.text
        font.pixelSize: Look.small
        font.weight: Font.Medium
        color: checked ? Look.accent : Look.textSecondary
    }
    MouseArea {
        anchors.fill: parent
        onClicked: clicked()
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
    }
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.checked: checked
}

// Week Strip (compact 7-day horizontal scroll)
Item {
    id: weekStripRoot
    property CalendarEngine eng

    signal daySelected(QDateTime date)

    implicitHeight: 80
    Layout.fillWidth: true

    Flickable {
        anchors.fill: parent
        contentWidth: dayItemWidth * 7 + 16
        contentHeight: parent.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AlwaysOff }

        property real dayItemWidth: 48

        Row {
            spacing: 8
            x: 8

            Repeater {
                model: 7
                delegate: WeekStripDay {
                    required property int modelData
                    width: weekStripRoot.dayItemWidth
                    height: parent.height
                    date: eng.viewStart.addDays(index)
                    isSelected: (function() {
                        const today = new Date()
                        const d = new Date(eng.viewStart.toString())
                        d.setDate(d.getDate() + index)
                        return d.toDateString() === today.toDateString()
                    })()
                    onClicked: daySelected(QDateTime.fromSecsSinceEpoch(date.getTime() / 1000))
                }
            }
        }
    }
}

// Single day in week strip
Item {
    id: weekStripDayRoot
    property QDateTime date
    property bool isSelected
    signal clicked()

    Column {
        anchors.centerIn: parent
        spacing: 4

        TaosText {
            text: date.toString("ddd")
            font.pixelSize: Look.caption
            font.weight: Font.Medium
            color: isSelected ? Look.accent : Look.textSecondary
            horizontalAlignment: Text.AlignHCenter
        }
        TaosText {
            text: date.toString("d")
            font.pixelSize: 20
            font.weight: Font.DemiBold
            color: isSelected ? Look.accent : Look.text
            horizontalAlignment: Text.AlignHCenter
        }
        Rectangle {
            width: isSelected ? 6 : 0
            height: 6
            radius: 3
            color: Look.accent
        }
    }
    MouseArea {
        anchors.fill: parent
        onClicked: clicked()
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
    }
    Accessible.role: Accessible.Button
    Accessible.name: date.toString("MMMM d, yyyy")
    Accessible.checked: isSelected
}

// Day Agenda (vertical list of events for the day)
Item {
    id: dayAgendaRoot
    property CalendarEngine eng

    signal eventClicked(variant event)
    signal createEventAt(QDateTime dateTime)

    Flickable {
        anchors.fill: parent
        clip: true
        contentHeight: column.implicitHeight
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id: column
            width: parent.width
            spacing: 0

            // Hourly timeline
            Repeater {
                model: 24
                delegate: HourSlot {
                    required property int modelData
                    width: parent.width
                    hour: modelData
                    events: getEventsForHour(modelData)
                }
            }

            // Empty state
            Item {
                id: emptyState
                width: parent.width
                height: parent.height - 24 * 60
                visible: column.implicitHeight < parent.height
                Column {
                    anchors.centerIn: parent
                    spacing: 8
                    TaosText {
                        text: qsTr("No events")
                        font.pixelSize: Look.body
                        color: Look.textTertiary
                        horizontalAlignment: Text.AlignHCenter
                    }
                    TaosButton {
                        text: qsTr("New Event")
                        glyph: "plus"
                        variant: "primary"
                        onClicked: createEventAt(QDateTime.currentDateTime())
                    }
                }
            }
        }
    }

    function getEventsForHour(hour) {
        if (!eng) return []
        const viewStart = new Date(eng.viewStart.toString())
        const slotStart = new Date(viewStart.getTime() + hour * 3600000)
        const slotEnd = new Date(slotStart.getTime() + 3600000)
        const events = []
        for (const ev of eng.events) {
            const evStart = new Date(ev.start)
            const evEnd = new Date(ev.end)
            if (evStart < slotEnd && evEnd > slotStart) {
                events.push(ev)
            }
        }
        return events
    }
}

// Hour slot in day agenda
Item {
    id: hourSlotRoot
    property int hour
    property var events: []

    implicitHeight: 60
    Layout.fillWidth: true

    Row {
        anchors.fill: parent
        spacing: 0

        // Time label
        Item {
            width: 48
            height: parent.height
            TaosText {
                anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                text: (hour < 10 ? "0" : "") + hour + ":00"
                font.pixelSize: Look.caption
                color: Look.textTertiary
                horizontalAlignment: Text.AlignRight
            }
        }

        Rectangle { width: 1; color: Look.hairline }

        // Events in this hour
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Repeater {
                model: events
                delegate: AgendaEventCard {
                    required property variant modelData
                    anchors { top: parent.top; left: parent.left; right: parent.right }
                    event: modelData
                    onClicked: hourSlotRoot.clicked(modelData)
                }
            }

            // Empty slot - tap to create
            MouseArea {
                anchors.fill: parent
                visible: events.length === 0
                onClicked: {
                    const date = new Date(eng.viewStart.toString())
                    date.setHours(hour)
                    createEventAt(QDateTime.fromSecsSinceEpoch(date.getTime() / 1000))
                }
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
            }
        }
    }

    signal clicked(variant event)
}

// Agenda event card (compact)
Item {
    id: agendaEventCardRoot
    property variant event

    signal clicked(variant event)

    implicitHeight: 48
    Layout.fillWidth: true

    Rectangle {
        anchors { fill: parent; margins: 8 }
        radius: 8
        color: event.color || Look.accent
        border.width: 1
        border.color: Look.hairline

        Row {
            anchors.fill: parent
            anchors.margins: 10
            spacing: 10

            // Time
            Column {
                spacing: 2
                TaosText {
                    text: formatTime(event.start)
                    font.pixelSize: Look.small
                    font.weight: Font.Medium
                    color: event.color ? Look.accentText : Look.text
                }
                TaosText {
                    visible: !event.allDay
                    text: qsTr("%1 – %2").arg(formatTime(event.start), formatTime(event.end))
                    font.pixelSize: Look.caption
                    color: event.color ? Qt.tint(Look.accentText, 0.8) : Look.textSecondary
                }
            }

            // Title & location
            Column {
                Layout.fillWidth: true
                spacing: 2
                TaosText {
                    text: event.title
                    font.pixelSize: Look.body
                    color: event.color ? Look.accentText : Look.text
                    elide: Text.ElideRight
                }
                TaosText {
                    visible: event.location
                    text: event.location
                    font.pixelSize: Look.caption
                    color: event.color ? Qt.tint(Look.accentText, 0.7) : Look.textTertiary
                }
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        onClicked: clicked(event)
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
    }
    Accessible.role: Accessible.Button
    Accessible.name: qsTr("%1, %2 – %3").arg(event.title, formatTime(event.start), formatTime(event.end))

    function formatTime(dt) {
        const d = new Date(dt)
        return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    }
}
