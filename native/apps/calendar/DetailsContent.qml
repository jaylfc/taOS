// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// What an event says, and what can be done with it: a new date and time, next week, edit, delete.
ColumnLayout {
    id: root
    required property var engine
    property bool compact: false
    signal editAsked()
    signal deleteAsked()
    signal done()
    spacing: Look.space3

    readonly property var info: engine.detail.key !== undefined ? engine.detail : ({})
    property var values: ({})
    property var before: ({})
    property string problem: ""
    // refill when another event is shown, or this one changed, but never over what is being typed
    onInfoChanged: {
        if (info.key === undefined)
            return
        const next = { date: info.date, start: info.start, end: info.end, version: info.version }
        if (before.key !== info.key) {
            values = next
        } else {
            const merged = Object.assign({}, values)
            for (const f in next)
                if (values[f] === before[f])
                    merged[f] = next[f]
            merged.version = next.version
            values = merged
        }
        before = Object.assign({ key: info.key }, next)
        problem = ""
    }
    function set(field, value) {
        const next = Object.assign({}, values)
        next[field] = value
        values = next
        problem = ""
    }
    function save() {
        problem = engine.reschedule(info.key, values)
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        Rectangle {
            implicitWidth: 10; implicitHeight: 10; radius: 3
            color: Look.hue(root.info.hue || "grey")
            Layout.alignment: Qt.AlignVCenter
        }
        TaosText {
            objectName: "cal.popover.title"
            Layout.fillWidth: true
            text: root.info.title || ""
            wrapMode: Text.Wrap
            font.pixelSize: Look.cardTitle
            font.weight: Font.DemiBold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        RoundButton {
            objectName: "cal.popover.close"
            size: root.compact ? 48 : 28
            glyph: "x"
            accessibleName: qsTr("Close")
            onClicked: root.done()
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        TaosText {
            Layout.fillWidth: true
            text: root.info.when || ""
            wrapMode: Text.Wrap
            tabular: true
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
        Repeater {
            model: [root.info.zone || "", root.info.repeats ? qsTr("Repeats") : "", root.info.calendarName || "", root.info.place || ""]
            delegate: TaosText {
                required property string modelData
                Layout.fillWidth: true
                visible: modelData !== ""
                text: modelData
                wrapMode: Text.Wrap
                font.pixelSize: Look.small
                color: Look.textSecondary
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
    }
    TaosText {
        Layout.fillWidth: true
        visible: text !== ""
        text: root.info.notes || ""
        wrapMode: Text.Wrap
        maximumLineCount: 8
        elide: Text.ElideRight
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: (root.info.attendees || []).length > 0
        spacing: Look.space2
        SideLabel { text: qsTr("People") }
        Repeater {
            model: root.info.attendees || []
            delegate: RowLayout {
                id: who
                required property var modelData
                Layout.fillWidth: true
                spacing: Look.space2
                Avatar { name: who.modelData.name || who.modelData.email; size: 28; person: true; filled: true }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    TaosText {
                        Layout.fillWidth: true
                        text: who.modelData.name || who.modelData.email
                        elide: Text.ElideRight
                        Accessible.ignored: false
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text + (who.modelData.email ? ", " + who.modelData.email : "")
                    }
                    TaosText {
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: who.modelData.name ? who.modelData.email : ""
                        elide: Text.ElideMiddle
                        font.pixelSize: Look.caption
                        color: Look.textSecondary
                    }
                }
            }
        }
    }

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Look.hairline }

    DateField {
        objectName: "cal.popover.date"
        Layout.fillWidth: true
        engine: root.engine
        compact: root.compact
        accessibleName: qsTr("Event date")
        value: root.values.date || ""
        onPicked: function(date) { root.set("date", date) }
        onEntered: root.save()
    }
    RowLayout {
        Layout.fillWidth: true
        visible: !root.info.allDay
        spacing: Look.space2
        TimeField {
            objectName: "cal.popover.start"
            Layout.fillWidth: true
            engine: root.engine
            compact: root.compact
            accessibleName: qsTr("Start time")
            value: root.values.start || ""
            onPicked: function(time) { root.set("start", time) }
            onEntered: root.save()
        }
        TaosText { text: qsTr("to"); color: Look.textSecondary }
        TimeField {
            objectName: "cal.popover.end"
            Layout.fillWidth: true
            engine: root.engine
            compact: root.compact
            accessibleName: qsTr("End time")
            value: root.values.end || ""
            onPicked: function(time) { root.set("end", time) }
            onEntered: root.save()
        }
    }
    TaosText {
        objectName: "cal.popover.problem"
        Layout.fillWidth: true
        visible: text !== ""
        text: root.problem
        wrapMode: Text.Wrap
        color: Look.danger
        font.pixelSize: Look.small
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
    PillButton {
        objectName: "cal.popover.save"
        Layout.fillWidth: true
        Layout.preferredHeight: root.compact ? 48 : 34
        text: qsTr("Save date and time")
        accessibleName: qsTr("Save event")
        enabled: !root.engine.saving
        onClicked: root.save()
    }
    PillButton {
        objectName: "cal.popover.moveNextWeek"
        Layout.fillWidth: true
        Layout.preferredHeight: root.compact ? 48 : 34
        variant: "primary"
        text: root.info.moveLabel || ""
        accessibleName: qsTr("Move to Next Week")
        enabled: !root.engine.saving
        onClicked: root.engine.nextWeek(root.info.key)
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        PillButton {
            objectName: "cal.popover.edit"
            Layout.fillWidth: true
            Layout.preferredHeight: root.compact ? 48 : 34
            glyph: "pencil"
            text: qsTr("Edit")
            onClicked: root.editAsked()
        }
        PillButton {
            objectName: "cal.popover.delete"
            Layout.fillWidth: true
            Layout.preferredHeight: root.compact ? 48 : 34
            glyph: "trash"
            danger: true
            text: qsTr("Delete")
            enabled: !root.engine.saving
            onClicked: root.deleteAsked()
        }
    }
}
