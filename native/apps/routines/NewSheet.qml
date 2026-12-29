// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// New routine, in steps: a preset or an empty one, then what it asks for.
FormSheet {
    id: root
    objectName: "newSheet"
    property var engine
    property string step: "choose" // choose | preset | form
    property int presetId: 0
    readonly property var preset: engine.presets.find((p) => p.id === presetId) || null

    title: step === "choose" ? qsTr("New routine") : step === "preset" ? (preset ? preset.name : qsTr("Preset"))
                                                                        : qsTr("New routine")
    busy: engine.busy === "create" || engine.busy === "preset"

    function start(id) {
        engine.clearMessages()
        engine.loadPresets()
        presetId = id
        step = id ? "preset" : "choose"
        form.load({})
        open()
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        RoundButton {
            objectName: "sheetBack"
            visible: root.step !== "choose"
            enabled: !root.busy
            glyph: "chevron-left"
            accessibleName: qsTr("Back")
            onClicked: { root.engine.clearMessages(); root.step = "choose" }
        }
        TaosText {
            objectName: "sheetTitle"
            Layout.fillWidth: true
            text: root.title
            wrapMode: Text.Wrap
            font.pixelSize: Look.heading
            font.weight: Font.Bold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        RoundButton {
            objectName: "sheetClose"
            enabled: !root.busy
            glyph: "x"
            accessibleName: qsTr("Close")
            onClicked: root.dismiss()
        }
    }

    ColumnLayout {
        visible: root.step === "choose"
        Layout.fillWidth: true
        spacing: Look.space2
        CardGroup {
            CardRow {
                first: true
                glyph: "plus"
                title: qsTr("Start empty")
                detail: qsTr("Name it and pick a time")
                PillButton {
                    objectName: "startEmpty"
                    big: true
                    text: qsTr("Choose")
                    accessibleName: qsTr("Start with an empty routine")
                    onClicked: root.step = "form"
                }
            }
        }
        TaosText {
            Layout.topMargin: Look.space2
            text: qsTr("Presets")
            font.pixelSize: Look.line
            font.weight: Font.DemiBold
            color: Look.textSecondary
        }
        Skeleton {
            Layout.fillWidth: true
            Layout.preferredHeight: 120
            radius: Look.radiusRow
            visible: !root.engine.presetsLoaded && root.engine.presetsError === ""
        }
        NoteCard {
            objectName: "presetsError"
            visible: root.engine.presetsError !== ""
            tone: "warning"
            glyph: "wifi-off"
            title: root.engine.presetsError
            buttonText: qsTr("Try again")
            onPressed: root.engine.loadPresets()
        }
        TaosText {
            visible: root.engine.presetsLoaded && root.engine.presets.length === 0
            text: qsTr("The controller has none.")
            color: Look.textSecondary
        }
        CardGroup {
            visible: root.engine.presets.length > 0
            Repeater {
                model: root.engine.presets
                CardRow {
                    id: entry
                    required property var modelData
                    required property int index
                    first: index === 0
                    title: modelData.name
                    detail: modelData.description
                    PillButton {
                        objectName: "preset_" + entry.modelData.id
                        big: true
                        text: qsTr("Choose")
                        accessibleName: qsTr("Preset %1").arg(entry.modelData.name)
                        onClicked: { root.presetId = entry.modelData.id; root.step = "preset" }
                    }
                }
            }
        }
    }

    PresetStep {
        visible: root.step === "preset"
        engine: root.engine
        preset: root.preset
        onCancelled: root.close()
        onCopied: (task) => {
            form.load({ name: task.name, schedule: task.schedule, command: task.command, description: task.description })
            root.step = "form"
        }
    }

    RoutineForm {
        id: form
        visible: root.step === "form"
        engine: root.engine
        onCancelled: root.close()
        onSubmitted: (fields) => root.engine.create(fields)
    }

    Connections {
        target: root.engine
        function onDone(op, ok) { if (ok && (op === "create" || op === "preset")) root.close() }
    }
}
