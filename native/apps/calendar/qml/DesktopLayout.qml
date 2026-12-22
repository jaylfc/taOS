// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import Taos.Calendar 1.0

// Desktop layout: Toolbar + Sidebar + WeekGrid/MonthGrid/DayView
Item {
    id: root
    property CalendarEngine eng
    property TaosWindow win

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Toolbar {
            id: toolbar
            Layout.fillWidth: true
            eng: eng
            win: win
            onViewModeChanged: eng.viewMode = (mode === "day" ? 0 : mode === "week" ? 1 : 2)
            onNewEvent: eventPopover.openForNew(root.viewStart)
            onGoToday: eng.goToday()
            onGoPrev: eng.goPrev()
            onGoNext: eng.goNext()
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Sidebar
            Sidebar {
                id: sidebar
                Layout.fillHeight: true
                Layout.preferredWidth: 320
                Layout.minimumWidth: 260
                Layout.maximumWidth: 400
                visible: !win.phone
                eng: eng
                onCalendarToggled: eng.refresh()
                onCreateCalendar: createCalDialog.open()
            }

            Rectangle { Layout.fillHeight: true; width: 1; color: Look.hairline; visible: !win.phone }

            // Center: Week Grid / Day View / Month View
            StackView {
                id: centerView
                Layout.fillWidth: true
                Layout.fillHeight: true
                initialItem: weekGrid
            }

            Component {
                id: weekGrid
                WeekGrid {
                    anchors.fill: parent
                    eng: eng
                    win: win
                    onEventClicked: eventPopover.openForEvent(event)
                    onEventDragStart: dragHandler.startDrag(event)
                    onEventResizeStart: dragHandler.startResize(event)
                    onCreateEventAt: eventPopover.openForNew(dateTime)
                }
            }

            Component {
                id: dayView
                DayView {
                    anchors.fill: parent
                    eng: eng
                    win: win
                    onEventClicked: eventPopover.openForEvent(event)
                    onCreateEventAt: eventPopover.openForNew(dateTime)
                }
            }

            Component {
                id: monthView
                MonthView {
                    anchors.fill: parent
                    eng: eng
                    win: win
                    onDayClicked: { eng.viewMode = 0; eng.setViewRange(startOfDay(date), endOfDay(date)) }
                    onCreateEventAt: eventPopover.openForNew(dateTime)
                }
            }

            Connections {
                target: eng
                function onViewModeChanged() {
                    if (eng.viewMode === 0) centerView.replace(dayView)
                    else if (eng.viewMode === 1) centerView.replace(weekGrid)
                    else centerView.replace(monthView)
                }
                Component.onCompleted: {
                    if (eng.viewMode === 0) centerView.replace(dayView)
                    else if (eng.viewMode === 1) centerView.replace(weekGrid)
                    else centerView.replace(monthView)
                }
            }
        }
    }

    // Event Popover (liquid glass)
    EventPopover {
        id: eventPopover
        eng: eng
        win: win
    }

    // Create Calendar Dialog
    CreateCalendarDialog {
        id: createCalDialog
        eng: eng
    }

    // Drag handler for drag-to-move/resize
    DragHandler {
        id: dragHandler
        eng: eng
        win: win
    }

    // Undo stack
    UndoStack {
        id: undoStack
    }
}
