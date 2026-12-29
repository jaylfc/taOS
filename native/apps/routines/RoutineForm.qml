// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The fields of a routine, new or changed. The agent is chosen once: the
// controller has no way to change it.
ColumnLayout {
    id: root
    objectName: "routineForm"
    property var engine
    property bool editing: false
    property string agentName: ""
    // looked up when shown: a deep link can open the sheet before the agents are read
    readonly property string agentTitle: {
        const known = engine ? engine.agents.find((a) => a.name === agentName) : null
        return known ? known.title : agentName
    }
    readonly property bool complete: name.text.trim() !== "" && command.text.trim() !== "" && picker.about.ok === true
    signal cancelled()
    signal submitted(var fields)
    Layout.fillWidth: true
    spacing: Look.space3

    function load(row) {
        name.text = row.name || ""
        command.text = row.command || ""
        words.text = row.description || ""
        agentName = row.agentName || ""
        agent.currentIndex = 0
        picker.load(row.schedule || "")
    }
    function submit() {
        if (!complete || engine.busy !== "")
            return
        submitted({ name: name.text, command: command.text, description: words.text, schedule: picker.cron,
                    agent: editing ? "" : agent.currentValue })
    }

    FormField {
        Layout.fillWidth: true
        label: qsTr("Name")
        TaosField {
            id: name
            objectName: "name"
            Layout.fillWidth: true
            accessibleName: qsTr("Name")
            placeholderText: qsTr("Morning brief")
            onAccepted: root.submit()
        }
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Agent")
        help: root.editing ? qsTr("The agent cannot be changed. Make a new routine instead.")
              : root.engine.agentsFailed ? qsTr("The agents could not be read. You can add it without one.") : ""
        TaosText {
            objectName: "agentFixed"
            visible: root.editing
            text: root.agentTitle || qsTr("None")
        }
        TaosCombo {
            id: agent
            objectName: "agent"
            Layout.fillWidth: true
            visible: !root.editing
            accessibleName: qsTr("Agent")
            textRole: "title"
            valueRole: "name"
            model: [{ name: "", title: qsTr("No agent") }].concat(root.engine.agents)
            currentIndex: 0
        }
    }
    SchedulePicker {
        id: picker
        engine: root.engine
        Layout.fillWidth: true
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Command")
        TaosField {
            id: command
            objectName: "command"
            Layout.fillWidth: true
            accessibleName: qsTr("Command")
            placeholderText: "create_backup"
            font.family: Look.monoFamily
            onAccepted: root.submit()
        }
    }
    FormField {
        Layout.fillWidth: true
        label: qsTr("Instructions (optional)")
        TaosArea {
            id: words
            objectName: "description"
            Layout.fillWidth: true
            accessibleName: qsTr("Instructions")
            rows: 3
        }
    }
    TaosText {
        objectName: "formError"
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
        Item { Layout.fillWidth: true }
        PillButton {
            objectName: "formCancel"
            big: true
            enabled: root.engine.busy === ""
            text: qsTr("Cancel")
            onClicked: root.cancelled()
        }
        PillButton {
            objectName: "formSubmit"
            big: true
            variant: "primary"
            enabled: root.complete && root.engine.busy === ""
            text: root.engine.busy === "create" || root.engine.busy === "update" ? qsTr("Saving...")
                  : root.editing ? qsTr("Save changes") : qsTr("Add routine")
            onClicked: root.submit()
        }
    }
}
