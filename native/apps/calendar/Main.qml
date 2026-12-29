// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Calendar: day, week and month over the person's calendars; under 720 px a week strip and a day list.
// Keys: 1 Day, 2 Week, 3 Month, T Today, Left/Right back and forward, N or Ctrl+N New Event,
// Ctrl+Z undo, Escape close. On an event: Enter details, Alt+arrows move, Alt+Shift+Up/Down resize,
// Delete removes. Deep links: --view day|week|month, --date yyyy-MM-dd, --event <key>, --new.
TaosWindow {
    id: win
    objectName: "calendarWindow"
    width: 1320
    height: 860
    minimumWidth: 360
    minimumHeight: 480
    title: qsTr("Calendar")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool compact: Look.isCompact(width)
    readonly property bool typing: editor.opened || scope.opened
    property string openKey: ""
    property Item anchorItem: null
    property string pendingEvent: ""
    property bool pendingNew: false

    CalendarEngine {
        id: calendarData
        objectName: "calendarEngine"
        session: Taos.session
        running: win.signedIn && win.visible
        compact: win.compact
        onChanged: win.follow()
        onDetailChanged: if (detail.key === undefined) win.openKey = ""
                         else win.openKey = detail.key
    }

    function openEvent(key, item) {
        anchorItem = item
        openKey = key
        calendarData.open(key)
    }
    function closeEvent() {
        openKey = ""
        calendarData.close()
    }
    function editEvent(key) {
        const values = calendarData.form(key)
        if (values.key === undefined)
            return
        closeEvent()
        editor.begin(values)
    }
    function newEvent(date, row) {
        closeEvent()
        editor.begin(calendarData.blank(date || "", row === undefined ? -1 : row))
    }
    function arg(args, name) {
        for (let i = 0; i < args.length; i++)
            if (args[i] === name && i + 1 < args.length)
                return args[i + 1]
        return ""
    }
    function start(args) {
        if (arg(args, "--view") !== "")
            calendarData.view = arg(args, "--view")
        if (arg(args, "--date") !== "")
            calendarData.anchor = arg(args, "--date")
        if (arg(args, "--select") !== "")
            calendarData.selected = arg(args, "--select")
        pendingEvent = arg(args, "--event")
        pendingNew = args.indexOf("--new") >= 0
        follow()
    }
    function follow() {
        if (!calendarData.loaded)
            return
        if (pendingNew) {
            pendingNew = false
            newEvent()
        }
        if (pendingEvent !== "") {
            const key = pendingEvent
            pendingEvent = ""
            Qt.callLater(function() {
                openEvent(key, compact ? null : (week.visible ? week.blockFor(key) : null))
            })
        }
    }

    Component.onCompleted: start(Taos.arguments)
    Connections {
        target: Taos
        function onActivated(args) {
            win.start(args)
            win.raise()
            win.requestActivate()
        }
    }

    Shortcut { sequences: ["Ctrl+N", "N", "C"]; enabled: win.signedIn && !win.typing; onActivated: win.newEvent() }
    Shortcut { sequence: "1"; enabled: !win.typing && !win.compact; onActivated: calendarData.view = "day" }
    Shortcut { sequence: "2"; enabled: !win.typing && !win.compact; onActivated: calendarData.view = "week" }
    Shortcut { sequence: "3"; enabled: !win.typing && !win.compact; onActivated: calendarData.view = "month" }
    Shortcut { sequence: "T"; enabled: !win.typing && win.openKey === ""; onActivated: calendarData.goToday() }
    Shortcut { sequence: "Left"; enabled: !win.typing && win.openKey === ""; onActivated: calendarData.step(-1) }
    Shortcut { sequence: "Right"; enabled: !win.typing && win.openKey === ""; onActivated: calendarData.step(1) }
    Shortcut { sequence: "Ctrl+Z"; enabled: !win.typing && calendarData.canUndo; onActivated: calendarData.undo() }
    Shortcut { sequences: ["Ctrl+R", "F5"]; enabled: win.signedIn; onActivated: calendarData.refresh() }
    Shortcut { sequence: "Escape"; enabled: week.dragging; onActivated: week.cancelDrag() }
    Shortcut { sequence: "Escape"; enabled: !week.dragging && win.openKey !== "" && !win.typing; onActivated: win.closeEvent() }

    SignInForm {
        objectName: "signIn"
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("Calendar")
    }

    ColumnLayout {
        anchors.fill: parent
        visible: win.signedIn
        spacing: 0

        CalToolbar {
            Layout.fillWidth: true
            visible: !win.compact
            engine: calendarData
            listCalendars: win.width < 980
            onNewAsked: win.newEvent()
            onCalendarsAsked: calendarsSheet.open()
        }
        StatusBanner {
            objectName: "cal.banner"
            Layout.fillWidth: true
            shown: calendarData.away && calendarData.loaded
            wrap: win.compact
            glyph: "wifi-off"
            text: shown ? qsTr("Cannot reach the controller. Showing what was loaded.") : ""
            actionText: qsTr("Try again")
            actionObjectName: "cal.retry"
            onAction: calendarData.refresh()
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            RowLayout {
                anchors.fill: parent
                spacing: 0
                visible: !win.compact && !calendarData.refused && (calendarData.loaded || !calendarData.away)
                Sidebar {
                    Layout.fillHeight: true
                    Layout.preferredWidth: Look.sideShort
                    visible: win.width >= 980
                    engine: calendarData
                    onEventAsked: function(key, item) { win.openEvent(key, item) }
                }
                Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: Look.hairline; visible: win.width >= 980 }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    TimeGrid {
                        id: week
                        anchors.fill: parent
                        visible: calendarData.view !== "month" && calendarData.loaded
                        engine: calendarData
                        openKey: win.openKey
                        onOpenAsked: function(key, item) { win.openEvent(key, item) }
                        onNewAsked: function(date, row) { win.newEvent(date, row) }
                        onDismissAsked: win.closeEvent()
                    }
                    MonthView {
                        anchors.fill: parent
                        visible: calendarData.view === "month" && calendarData.loaded
                        engine: calendarData
                        onOpenAsked: function(key, item) { win.openEvent(key, item) }
                        onNewAsked: function(date) { win.newEvent(date) }
                    }
                    GridSkeleton { anchors.fill: parent; visible: !calendarData.loaded && !calendarData.away }
                }
            }
            PhoneView {
                anchors.fill: parent
                visible: win.compact && !calendarData.refused && (calendarData.loaded || !calendarData.away)
                engine: calendarData
                onOpenAsked: function(key) { win.openEvent(key, null) }
                onNewAsked: win.newEvent()
                onCalendarsAsked: calendarsSheet.open()
            }

            // Nothing planned: a quiet card that leaves the grid usable around it
            Rectangle {
                objectName: "cal.empty"
                visible: !win.compact && calendarData.loaded && calendarData.eventCount === 0 && calendarData.view !== "month"
                         && !calendarData.refused
                anchors.centerIn: parent
                anchors.horizontalCenterOffset: win.width >= 980 ? Look.sideShort / 2 : 0
                width: emptyText.implicitWidth + 2 * Look.space6
                height: emptyText.implicitHeight + 2 * Look.space5
                radius: Look.radiusCard
                color: Look.raised
                border.width: 1
                border.color: Look.hairline
                Accessible.role: Accessible.StaticText
                Accessible.name: emptyText.title + ". " + emptyText.detail
                EmptyState {
                    id: emptyText
                    anchors.centerIn: parent
                    glyph: "calendar"
                    title: qsTr("Nothing planned")
                    detail: qsTr("Press New Event, or N, to add something.")
                }
            }
            ColumnLayout {
                objectName: "cal.refused"
                visible: calendarData.refused
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * Look.space5, 420)
                EmptyState {
                    Layout.fillWidth: true
                    glyph: "lock"
                    tone: "warning"
                    title: qsTr("No access to this calendar")
                    detail: calendarData.problem
                }
            }
            ColumnLayout {
                objectName: "cal.away"
                visible: calendarData.away && !calendarData.loaded
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * Look.space5, 420)
                spacing: Look.space4
                EmptyState {
                    Layout.fillWidth: true
                    glyph: "wifi-off"
                    tone: "warning"
                    title: qsTr("Cannot reach the controller")
                    detail: qsTr("Trying again. Your calendar appears as soon as it answers.")
                }
                PillButton {
                    Layout.alignment: Qt.AlignHCenter
                    big: true
                    text: qsTr("Try again")
                    onClicked: calendarData.refresh()
                }
            }
            NoticeBar {
                anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: win.compact ? 88 : Look.space5 }
                maxWidth: parent.width - 2 * Look.space4
                engine: calendarData
            }
        }
    }

    EventDetails {
        engine: calendarData
        compact: win.compact
        anchorItem: win.anchorItem
        shown: win.signedIn && win.openKey !== "" && calendarData.detail.key === win.openKey
        onCloseAsked: win.closeEvent()
        onEditAsked: win.editEvent(win.openKey)
    }
    EventEditor {
        id: editor
        engine: calendarData
    }
    ScopeSheet {
        id: scope
        engine: calendarData
    }
    FormSheet {
        id: calendarsSheet
        boxName: "cal.calendarsSheet"
        boxWidth: 360
        title: qsTr("Calendars")
        TaosText {
            Layout.fillWidth: true
            text: qsTr("Calendars")
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
        }
        CalendarList { Layout.fillWidth: true; engine: calendarData }
        PillButton {
            objectName: "cal.calendars.done"
            Layout.fillWidth: true
            Layout.preferredHeight: calendarsSheet.compactLayout ? 48 : 34
            text: qsTr("Done")
            onClicked: calendarsSheet.close()
        }
    }
}
