// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Liquid-Glass Event Detail Popover
Popup {
    id: root
    property CalendarEngine eng
    property TaosWindow win

    property variant currentEvent: null
    property bool isNew: false
    property QDateTime newEventDate: QDateTime.currentDateTime()

    width: Math.min(win.width * 0.9, 480)
    height: Math.min(win.height * 0.85, 560)
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    enter: Transition {
        PropertyAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast }
        PropertyAnimation { property: "scale"; from: 0.95; to: 1; duration: Look.fast }
    }
    exit: Transition {
        PropertyAnimation { property: "opacity"; to: 0; duration: Look.fast }
        PropertyAnimation { property: "scale"; to: 0.95; duration: Look.fast }
    }

    signal eventSaved(variant eventData)
    signal eventDeleted(string eventId)
    signal moveToNextWeek(string eventId)
    signal emailAttendees(variant event)

    function openForEvent(event) {
        currentEvent = event
        isNew = false
        // Populate form
        titleField.text = event.title
        startField.dateTime = QDateTime.fromString(event.start, Qt::ISODate)
        endField.dateTime = QDateTime.fromString(event.end, Qt::ISODate)
        allDayCheck.checked = event.allDay
        descField.text = event.description || ""
        locationField.text = event.location || ""
        attendeesField.text = (event.attendees || []).join(", ")
        calendarCombo.currentIndex = calendarCombo.find(event.calendarId)
        open()
    }

    function openForNew(dateTime) {
        currentEvent = null
        isNew = true
        newEventDate = dateTime
        titleField.text = ""
        startField.dateTime = dateTime
        endField.dateTime = dateTime.addSecs(3600)
        allDayCheck.checked = false
        descField.text = ""
        locationField.text = ""
        attendeesField.text = ""
        calendarCombo.currentIndex = 0
        open()
    }

    // Liquid glass background
    background: Rectangle {
        anchors.fill: parent
        radius: Look.radiusCard
        color: Look.glassTint
        border.width: 1
        border.color: Look.glassStroke
        layer.enabled: true
        layer.effect: ShaderEffect {
            fragmentShader: "
                uniform lowp sampler2D source;
                uniform lowp float opacity;
                varying highp vec2 qt_TexCoord0;
                void main() {
                    lowp vec4 c = texture2D(source, qt_TexCoord0);
                    // Frosted glass effect
                    gl_FragColor = vec4(c.rgb * 0.9 + vec3(0.15), c.a * opacity);
                }
            "
        }
    }

    contentItem: Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: column.implicitHeight + 24
        clip: true
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id: column
            width: parent.width
            spacing: 0

            // Header
            Rectangle {
                width: parent.width
                height: 56
                color: "transparent"
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 8

                    TaosText {
                        Layout.fillWidth: true
                        text: isNew ? qsTr("New Event") : qsTr("Event Details")
                        font.pixelSize: Look.heading - 2
                        font.weight: Font.DemiBold
                        color: Look.text
                        Accessible.role: Accessible.Heading
                    }

                    TaosButton {
                        glyph: "x"
                        compact: true
                        variant: "ghost"
                        accessibleName: qsTr("Close")
                        onClicked: root.close()
                    }
                }
            }

            Rectangle { width: parent.width; height: 1; color: Look.hairline; opacity: 0.3 }

            // Form
            Column {
                width: parent.width
                spacing: 16
                anchors.margins: 16

                // Title
                TaosField {
                    id: titleField
                    Layout.fillWidth: true
                    placeholderText: qsTr("Title")
                    accessibleName: qsTr("Event title")
                    onTextChanged: validate()
                }

                // Calendar selector
                TaosCombo {
                    id: calendarCombo
                    Layout.fillWidth: true
                    implicitHeight: 36
                    accessibleName: qsTr("Calendar")
                    textRole: "name"
                    model: eng.calendars
                    onModelChanged: {
                        if (model.length > 0 && currentIndex < 0) currentIndex = 0
                    }
                }

                // Date/Time row
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    TaosField {
                        id: startField
                        Layout.fillWidth: true
                        placeholderText: qsTr("Start")
                        accessibleName: qsTr("Start date and time")
                        inputMethodHints: Qt.ImhDate | Qt.ImhTime
                    }

                    TaosField {
                        id: endField
                        Layout.fillWidth: true
                        placeholderText: qsTr("End")
                        accessibleName: qsTr("End date and time")
                        inputMethodHints: Qt.ImhDate | Qt.ImhTime
                    }
                }

                // All day checkbox
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    TaosCheck {
                        id: allDayCheck
                        text: qsTr("All day")
                        accessibleName: qsTr("All day event")
                        onToggled: {
                            startField.placeholderText = checked ? qsTr("Date") : qsTr("Start")
                            endField.placeholderText = checked ? qsTr("Date") : qsTr("End")
                        }
                    }
                    Item { Layout.fillWidth: true }
                }

                // Description
                TaosField {
                    id: descField
                    Layout.fillWidth: true
                    placeholderText: qsTr("Description")
                    accessibleName: qsTr("Event description")
                    Layout.preferredHeight: 80
                }

                // Location
                TaosField {
                    id: locationField
                    Layout.fillWidth: true
                    placeholderText: qsTr("Location")
                    accessibleName: qsTr("Event location")
                }

                // Attendees
                TaosField {
                    id: attendeesField
                    Layout.fillWidth: true
                    placeholderText: qsTr("Attendees (comma-separated emails)")
                    accessibleName: qsTr("Attendee email addresses")
                }

                // Attendees preview
                AttendeesPreview {
                    id: attendeesPreview
                    emails: attendeesField.text.split(",").map(e => e.trim()).filter(e => e.length > 0)
                }

                // Action buttons
                Column {
                    spacing: 8
                    visible: !isNew

                    // Move to Next Week
                    TaosButton {
                        id: moveNextWeekBtn
                        Layout.fillWidth: true
                        text: qsTr("Move to Next Week")
                        glyph: "calendar-plus"
                        variant: "default"
                        accessibleName: qsTr("Move event to next week")
                        Accessible.role: Accessible.Button
                        onClicked: {
                            root.moveToNextWeek(currentEvent.id)
                            root.close()
                        }
                    }

                    // Email Attendees
                    TaosButton {
                        id: emailAttendeesBtn
                        Layout.fillWidth: true
                        text: qsTr("Email Attendees in taOS Mail")
                        glyph: "mail"
                        variant: "default"
                        accessibleName: qsTr("Email attendees in taOS Mail")
                        Accessible.role: Accessible.Button
                        enabled: (currentEvent.attendees || []).length > 0
                        onClicked: {
                            root.emailAttendees(currentEvent)
                            root.close()
                        }
                    }

                    // Edit (just keep open, changes are saved on close)
                    // Delete
                    TaosButton {
                        id: deleteBtn
                        Layout.fillWidth: true
                        text: qsTr("Delete Event")
                        glyph: "trash-2"
                        variant: "danger"
                        accessibleName: qsTr("Delete this event")
                        Accessible.role: Accessible.Button
                        onClicked: {
                            if (confirmDelete()) {
                                root.eventDeleted(currentEvent.id)
                                root.close()
                            }
                        }
                    }
                }

                // Save/Cancel for new event
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    visible: isNew

                    TaosButton {
                        Layout.fillWidth: true
                        text: qsTr("Cancel")
                        variant: "ghost"
                        onClicked: root.close()
                    }
                    TaosButton {
                        Layout.fillWidth: true
                        text: qsTr("Create")
                        variant: "primary"
                        enabled: titleField.text.length > 0
                        onClicked: saveEvent()
                    }
                }
            }
        }
    }

    function validate() {
        // Enable/disable save based on title
    }

    function saveEvent() {
        const data = {
            title: titleField.text,
            calendarId: calendarCombo.model[calendarCombo.currentIndex]?.id || "",
            start: startField.dateTime.toString(Qt.ISODate),
            end: endField.dateTime.toString(Qt.ISODate),
            allDay: allDayCheck.checked,
            description: descField.text,
            location: locationField.text,
            attendees: attendeesField.text.split(",").map(e => e.trim()).filter(e => e.length > 0)
        }
        root.eventSaved(data)
        root.close()
    }

    function confirmDelete() {
        // In a real app, show a confirmation dialog
        return true
    }

    // Keyboard shortcuts
    Keys.onEscapePressed: root.close()
    Shortcut { sequence: "Ctrl+S"; onActivated: if (!isNew) saveEvent() }
}

// Attendees preview with avatars
Item {
    id: attendeesPreviewRoot
    property var emails: []

    implicitHeight: emails.length > 0 ? 40 : 0
    Layout.fillWidth: true

    Row {
        spacing: 8
        TaosText {
            text: qsTr("Attendees:")
            font.pixelSize: Look.caption
            color: Look.textTertiary
            verticalAlignment: Text.AlignVCenter
        }
        Repeater {
            model: emails
            delegate: AttendeeChip {
                email: modelData
            }
        }
    }
}

// Attendee chip with email
Item {
    id: attendeeChipRoot
    property string email

    implicitHeight: 24
    implicitWidth: label.implicitWidth + 24

    Rectangle {
        anchors.fill: parent
        radius: 12
        color: Look.selection
        border.width: 1
        border.color: Look.hairline
    }
    TaosText {
        id: label
        anchors.centerIn: parent
        text: email
        font.pixelSize: Look.caption
        color: Look.text
        elide: Text.ElideRight
    }
    Accessible.role: Accessible.StaticText
    Accessible.name: qsTr("Attendee: %1").arg(email)
}
