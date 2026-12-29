// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// What a preset will add, and for which agent.
ColumnLayout {
    id: root
    objectName: "presetStep"
    property var engine
    property var preset: null
    readonly property var tasks: preset ? preset.tasks : []
    signal cancelled()
    signal copied(var task)
    Layout.fillWidth: true
    spacing: Look.space3

    CardGroup {
        Repeater {
            model: root.tasks
            CardRow {
                required property var modelData
                required property int index
                first: index === 0
                glyph: "clock"
                title: modelData.name
                detail: modelData.words + "\n" + modelData.command
            }
        }
    }
    TaosText {
        objectName: "presetRuns"
        Layout.fillWidth: true
        text: qsTr("The controller only carries out commands that are built into it. Others come due and do nothing.")
        wrapMode: Text.Wrap
        font.pixelSize: Look.small
        color: Look.textSecondary
    }
    NoteCard {
        objectName: "presetExists"
        visible: root.preset !== null && root.preset.exists > 0
        tone: "warning"
        glyph: "alert"
        title: qsTr("You have routines with these names already")
        detail: qsTr("Adding the preset again makes them a second time.")
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("For which agent")
        help: root.engine.agentsFailed ? qsTr("The agents could not be read.")
              : root.engine.agents.length === 0 ? qsTr("A preset needs an agent, and there is none yet.") : ""
        TaosCombo {
            id: agent
            objectName: "presetAgent"
            Layout.fillWidth: true
            accessibleName: qsTr("Agent")
            textRole: "title"
            valueRole: "name"
            model: [{ name: "", title: qsTr("Choose an agent") }].concat(root.engine.agents)
            currentIndex: 0
        }
    }
    TaosText {
        objectName: "presetError"
        Layout.fillWidth: true
        visible: text !== ""
        text: root.engine.actionError
        wrapMode: Text.Wrap
        color: Look.danger
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        PillButton {
            objectName: "presetCopy"
            visible: root.tasks.length === 1
            big: true
            enabled: root.engine.busy === ""
            text: qsTr("Edit first")
            onClicked: root.copied(root.tasks[0])
        }
        Item { Layout.fillWidth: true }
        PillButton {
            objectName: "presetCancel"
            big: true
            enabled: root.engine.busy === ""
            text: qsTr("Cancel")
            onClicked: root.cancelled()
        }
        PillButton {
            objectName: "presetAdd"
            big: true
            variant: "primary"
            enabled: root.engine.busy === "" && agent.currentIndex > 0 && root.tasks.length > 0
            text: root.engine.busy === "preset" ? qsTr("Adding...")
                  : root.tasks.length === 1 ? qsTr("Add 1 routine") : qsTr("Add %1 routines").arg(root.tasks.length)
            onClicked: root.engine.applyPreset(root.preset.id, agent.currentValue)
        }
    }
}
