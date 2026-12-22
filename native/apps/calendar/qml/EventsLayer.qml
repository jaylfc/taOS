// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Events layer: positions event cards on the week grid
Item {
    id: root
    property CalendarEngine eng
    property int hourHeight: 60
    property int headerHeight: 56
    property int dayWidth: 160
    property int timeColumnWidth: 56

    signal eventClicked(variant event)
    signal eventDragStart(variant event, real x, real y)
    signal eventResizeStart(variant event, real x, real y)

    // Compute event positions
    property var positionedEvents: (function() {
        if (!eng) return []
        const events = []
        for (const ev of eng.events) {
            const start = new Date(ev.start)
            const end = new Date(ev.end)
            const viewStart = new Date(eng.viewStart.toString())
            const viewEnd = new Date(eng.viewEnd.toString())

            // Check if event overlaps with view range
            if (end <= viewStart || start >= viewEnd) continue

            // Day index (0-6)
            const dayStart = new Date(viewStart)
            const dayIndex = Math.floor((Math.max(start, viewStart) - dayStart) / 86400000)
            if (dayIndex < 0 || dayIndex >= 7) continue

            // Y position (clamped to grid)
            const gridStart = Math.max(start, viewStart)
            const hour = gridStart.getHours() + gridStart.getMinutes() / 60
            const y = headerHeight + hour * hourHeight

            // Height based on duration
            const durationMs = Math.min(end, viewEnd) - Math.max(start, viewStart)
            const height = Math.max(30, (durationMs / 3600000) * hourHeight)

            // Check for overlapping events in same day for layout
            events.push({
                ...ev,
                dayIndex: dayIndex,
                y: y,
                height: height,
                x: timeColumnWidth + dayIndex * dayWidth,
                width: dayWidth - 8
            })
        }
        return layoutEvents(events)
    })()

    function layoutEvents(events) {
        // Simple collision detection: stack overlapping events
        const byDay = [[], [], [], [], [], [], []]
        for (const ev of events) {
            byDay[ev.dayIndex].push(ev)
        }

        for (let d = 0; d < 7; d++) {
            const dayEvents = byDay[d].sort((a, b) => a.y - b.y)
            const lanes = []
            for (const ev of dayEvents) {
                let lane = 0
                while (true) {
                    const conflict = lanes[lane]?.some(l => !(l.y + l.height <= ev.y || l.y >= ev.y + ev.height))
                    if (!conflict) break
                    lane++
                }
                if (!lanes[lane]) lanes[lane] = []
                lanes[lane].push(ev)
                ev.lane = lane
                ev.laneCount = lanes.length
            }
        }
        return events
    }

    // Render event cards
    Repeater {
        model: root.positionedEvents
        delegate: EventCard {
            required property variant modelData
            x: modelData.x + (modelData.lane || 0) * (modelData.width / (modelData.laneCount || 1) + 2)
            y: modelData.y
            width: modelData.width / (modelData.laneCount || 1)
            height: modelData.height
            event: modelData
            onClicked: root.eventClicked(modelData)
            onDragStart: root.eventDragStart(modelData, x, y)
            onResizeStart: root.eventResizeStart(modelData, x, y)
        }
    }
}
