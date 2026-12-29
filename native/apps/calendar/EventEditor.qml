// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// New event and edit. Only what was changed is sent; a change somebody else made meanwhile is shown in
// the fields that were not touched, and what was typed stays.
FormSheet {
    id: root
    required property var engine
    property var values: ({})
    property var original: ({})
    property string problem: ""
    property string lastDate: ""
    readonly property bool isNew: !values.key
    title: isNew ? qsTr("New Event") : qsTr("Edit Event")
    boxWidth: 520
    boxName: "cal.editor"
    busy: engine.saving
    readonly property int control: compactLayout ? 48 : 32

    readonly property var repeats: {
        const list = [{ text: qsTr("Never"), value: "" }, { text: qsTr("Every day"), value: "FREQ=DAILY" },
                      { text: qsTr("Every week"), value: "FREQ=WEEKLY" }, { text: qsTr("Every month"), value: "FREQ=MONTHLY" },
                      { text: qsTr("Every year"), value: "FREQ=YEARLY" }]
        const own = original.repeat || ""
        if (own !== "" && !list.some((r) => r.value === own))
            list.push({ text: qsTr("Custom"), value: own })
        return list
    }

    function begin(form) {
        original = Object.assign({}, form)
        values = Object.assign({}, form)
        lastDate = form.date || ""
        problem = ""
        open()
        fill()
        titleField.forceActiveFocus()
    }
    function fill() {
        titleField.text = values.title || ""
        placeField.text = values.place || ""
        notesField.text = values.notes || ""
        peopleField.text = values.people || ""
        repeatBox.currentIndex = repeatBox.indexOfValue(values.repeat || "")
        calendarBox.currentIndex = calendarBox.indexOfValue(values.calendarId || "")
    }
    function set(field, value) {
        if (values[field] === value)
            return
        const next = Object.assign({}, values)
        next[field] = value
        // a new first day takes the last one with it (typing passes through "no date")
        if (field === "date" && value !== "" && lastDate && values.endDate) {
            const shift = Date.parse(value) - Date.parse(lastDate)
            next.endDate = new Date(Date.parse(values.endDate) + shift).toISOString().slice(0, 10)
        }
        values = next
        if (field === "date" && value !== "")
            lastDate = value
        problem = ""
    }
    function save() {
        problem = engine.save(values, original)
        // deleted elsewhere: the next Save makes it again from what is typed
        if (problem !== "" && values.key && engine.form(values.key).key === undefined) {
            set("key", "")
            problem = qsTr("This event was deleted elsewhere. Your text is still here; Save makes it again.")
        }
    }

    Connections {
        target: root.engine
        function onSaved() { root.close() }
        function onSaveFailed(message) { root.problem = message }
        function onSaveConflict(current) {
            const merged = Object.assign({}, root.values)
            for (const f in current)
                if (f !== "key" && merged[f] === root.original[f])
                    merged[f] = current[f]
            merged.version = current.version
            root.values = merged
            root.original = Object.assign({}, current, { key: root.values.key })
            root.fill()
        }
    }

    TaosText {
        Layout.fillWidth: true
        text: root.title
        font.pixelSize: Look.heading
        font.weight: Font.DemiBold
        Accessible.ignored: false
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Title")
        TaosField {
            id: titleField
            objectName: "cal.editor.title"
            Layout.fillWidth: true
            implicitHeight: root.control
            accessibleName: qsTr("Title")
            placeholderText: qsTr("What is it?")
            maximumLength: 500
            onTextEdited: root.set("title", text)
            onAccepted: root.save()
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space3
        TaosText { text: qsTr("All day"); Layout.fillWidth: true }
        TaosSwitch {
            objectName: "cal.editor.allDay"
            label: qsTr("All day")
            checked: root.values.allDay === true
            onFlipped: function(on) { root.set("allDay", on) }
        }
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Starts")
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            DateField {
                objectName: "cal.editor.date"
                Layout.fillWidth: true
                engine: root.engine
                compact: root.compactLayout
                accessibleName: qsTr("Start date")
                value: root.values.date || ""
                onPicked: function(date) { root.set("date", date) }
                onEntered: root.save()
            }
            TimeField {
                objectName: "cal.editor.start"
                Layout.preferredWidth: 96
                visible: root.values.allDay !== true
                engine: root.engine
                compact: root.compactLayout
                accessibleName: qsTr("Start time")
                value: root.values.start || ""
                onPicked: function(time) { root.set("start", time) }
                onEntered: root.save()
            }
        }
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Ends")
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            DateField {
                objectName: "cal.editor.endDate"
                Layout.fillWidth: true
                engine: root.engine
                compact: root.compactLayout
                accessibleName: qsTr("End date")
                value: root.values.endDate || ""
                onPicked: function(date) { root.set("endDate", date) }
                onEntered: root.save()
            }
            TimeField {
                objectName: "cal.editor.end"
                Layout.preferredWidth: 96
                visible: root.values.allDay !== true
                engine: root.engine
                compact: root.compactLayout
                accessibleName: qsTr("End time")
                value: root.values.end || ""
                onPicked: function(time) { root.set("end", time) }
                onEntered: root.save()
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space3
        FormField {
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            label: qsTr("Calendar")
            visible: calendarBox.count > 0
            TaosCombo {
                id: calendarBox
                objectName: "cal.editor.calendar"
                Layout.fillWidth: true
                implicitHeight: root.control
                accessibleName: qsTr("Calendar")
                model: root.engine.calendars
                textRole: "name"
                valueRole: "id"
                onActivated: root.set("calendarId", currentValue)
            }
        }
        FormField {
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            label: qsTr("Repeats")
            TaosCombo {
                id: repeatBox
                objectName: "cal.editor.repeat"
                Layout.fillWidth: true
                implicitHeight: root.control
                accessibleName: qsTr("Repeats")
                model: root.repeats
                textRole: "text"
                valueRole: "value"
                onActivated: root.set("repeat", currentValue)
            }
        }
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Place")
        TaosField {
            id: placeField
            objectName: "cal.editor.place"
            Layout.fillWidth: true
            implicitHeight: root.control
            accessibleName: qsTr("Place")
            maximumLength: 500
            onTextEdited: root.set("place", text)
            onAccepted: root.save()
        }
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("People")
        TaosField {
            id: peopleField
            objectName: "cal.editor.people"
            Layout.fillWidth: true
            implicitHeight: root.control
            accessibleName: qsTr("People")
            placeholderText: qsTr("Sam <sam@example.org>, Alex")
            onTextEdited: root.set("people", text)
            onAccepted: root.save()
        }
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Notes")
        TaosArea {
            id: notesField
            objectName: "cal.editor.notes"
            Layout.fillWidth: true
            accessibleName: qsTr("Notes")
            maximumLength: 20000
            onEdited: if (root.opened) root.set("notes", text)
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: root.problem !== ""
        spacing: Look.space2
        Glyph { name: "alert"; size: 16; color: Look.danger; Layout.alignment: Qt.AlignTop }
        TaosText {
            objectName: "cal.editor.error"
            Layout.fillWidth: true
            text: root.problem
            wrapMode: Text.Wrap
            Accessible.ignored: false
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        Item { Layout.fillWidth: true; visible: !root.compactLayout }
        PillButton {
            objectName: "cal.editor.cancel"
            Layout.fillWidth: root.compactLayout
            Layout.preferredHeight: root.compactLayout ? 48 : 34
            text: qsTr("Cancel")
            enabled: !root.busy
            onClicked: root.dismiss()
        }
        PillButton {
            objectName: "cal.editor.save"
            Layout.fillWidth: root.compactLayout
            Layout.preferredHeight: root.compactLayout ? 48 : 34
            variant: "primary"
            text: root.busy ? qsTr("Saving...") : qsTr("Save")
            enabled: !root.busy
            onClicked: root.save()
        }
    }
}
