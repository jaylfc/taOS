// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// 7-Day Week Time-Grid with hourly rows, current-time needle, and event cards
Flickable {
    id: root
    property CalendarEngine eng
    property TaosWindow win

    signal eventClicked(variant event)
    signal eventDragStart(variant event, real x, real y)
    signal eventResizeStart(variant event, real x, real y)
    signal createEventAt(QDateTime dateTime)

    anchors.fill: parent
    clip: true
    contentWidth: parent.width
    contentHeight: hourCount * hourHeight + headerHeight
    boundsBehavior: Flickable.StopAtBounds

    property int hourCount: 24
    property int hourHeight: 60
    property int headerHeight: 56
    property int dayWidth: (width - timeColumnWidth) / 7
    property int timeColumnWidth: 56

    // Current time needle
    property QDateTime now: QDateTime.currentDateTime()
    property real needleY: headerHeight + ((now.time().hour() + now.time().minute() / 60) * hourHeight)

    Timer {
        interval: 60000 // Update needle every minute
        running: true
        repeat: true
        onTriggered: {
            now = QDateTime.currentDateTime()
            needleY = headerHeight + ((now.time().hour() + now.time().minute() / 60) * hourHeight)
        }
    }

    // Background grid
    Grid {
        id: gridBg
        x: timeColumnWidth
        y: headerHeight
        width: root.width - timeColumnWidth
        height: root.contentHeight - headerHeight
        columns: 7
        rows: hourCount
        spacing: 0

        Repeater {
            model: hourCount * 7
            delegate: Rectangle {
                width: dayWidth
                height: hourHeight
                color: (index / 7) % 2 === 0 ? Look.ground : Look.surface
                border.width: 0.5
                border.color: Look.hairline
            }
        }
    }

    // Hour labels (time column)
    Column {
        x: 0
        y: headerHeight
        spacing: 0
        Repeater {
            model: hourCount
            delegate: Item {
                width: timeColumnWidth
                height: hourHeight
                TaosText {
                    anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    text: (index < 10 ? "0" : "") + index + ":00"
                    font.pixelSize: Look.caption
                    color: Look.textTertiary
                    horizontalAlignment: Text.AlignRight
                }
            }
        }
    }

    // Day headers
    Row {
        x: timeColumnWidth
        y: 0
        width: root.width - timeColumnWidth
        height: headerHeight
        spacing: 0

        Repeater {
            model: 7
            delegate: DayHeader {
                required property int modelData
                width: dayWidth
                height: headerHeight
                date: eng.viewStart.addDays(index)
                isToday: (function() {
                    const today = new Date()
                    const d = new Date(eng.viewStart.toString())
                    d.setDate(d.getDate() + index)
                    return d.toDateString() === today.toDateString()
                })()
            }
        }
    }

    // Current time needle
    Rectangle {
        id: timeNeedle
        x: timeColumnWidth
        y: root.needleY
        width: root.width - timeColumnWidth
        height: 2
        color: Look.danger
        visible: (function() {
            const today = new Date()
            const viewStartDate = new Date(eng.viewStart.toString())
            const viewEndDate = new Date(eng.viewEnd.toString())
            return today >= viewStartDate && today <= viewEndDate
        })()
        z: 100

        // Needle label
        TaosText {
            x: -48
            y: -16
            width: 44
            height: 20
            text: now.toString("h:mm ap")
            font.pixelSize: Look.caption
            font.weight: Font.Medium
            color: Look.danger
            horizontalAlignment: Text.AlignRight
        }
    }

    // Events layer
    EventsLayer {
        id: eventsLayer
        anchors.fill: parent
        eng: eng
        hourHeight: root.hourHeight
        headerHeight: root.headerHeight
        dayWidth: root.dayWidth
        timeColumnWidth: root.timeColumnWidth
        onEventClicked: root.eventClicked(event)
        onEventDragStart: root.eventDragStart(event, x, y)
        onEventResizeStart: root.eventResizeStart(event, x, y)
    }

    // Empty space handler for creating new events
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        onClicked: {
            if (mouseY < headerHeight) return
            const dayIndex = Math.floor((mouseX - timeColumnWidth) / dayWidth)
            if (dayIndex < 0 || dayIndex >= 7) return
            const hour = (mouseY - headerHeight) / hourHeight
            const date = new Date(eng.viewStart.toString())
            date.setDate(date.getDate() + dayIndex)
            date.setHours(Math.floor(hour))
            date.setMinutes(Math.round((hour - Math.floor(hour)) * 60 / 15) * 15)
            createEventAt(QDateTime.fromSecsSinceEpoch(date.getTime() / 1000))
        }
    }
}

// Day header
Item {
    id: dayHeaderRoot
    property int modelData
    property QDateTime date
    property bool isToday

    TaosText {
        id: dayName
        x: 0; y: 4
        width: parent.width
        height: 20
        text: date.toString("ddd")
        font.pixelSize: Look.small
        font.weight: Font.Medium
        color: isToday ? Look.accent : Look.textSecondary
        horizontalAlignment: Text.AlignHCenter
    }
    TaosText {
        id: dayNumber
        x: 0; y: 24
        width: parent.width
        height: 28
        text: date.toString("d")
        font.pixelSize: 24
        font.weight: Font.DemiBold
        color: isToday ? Look.accent : Look.text
        horizontalAlignment: Text.AlignHCenter
    }
    Rectangle {
        anchors.bottom: parent.bottom
        height: isToday ? 2 : 0
        width: parent.width * 0.6
        anchors.horizontalCenter: parent.horizontalCenter
        color: Look.accent
        radius: 1
    }
}
