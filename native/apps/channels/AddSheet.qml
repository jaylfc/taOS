// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import "kinds.js" as Kinds

// Add a channel, in steps: its kind, then the agent and what the kind asks for.
FormSheet {
    id: root
    objectName: "addSheet"
    property var engine
    property string kind: ""
    readonly property var chosen: engine.kinds.find((k) => k.id === kind) || null
    readonly property string agentName: agent.currentValue || ""
    readonly property bool replaces: agentName !== "" && kind !== "" && engine.count >= 0
                                     && engine.existing(agentName, kind) !== 0

    title: chosen ? qsTr("Add %1").arg(chosen.name) : qsTr("Add channel")
    busy: engine.busy === "add"

    function start(kindId) {
        engine.clearMessages()
        engine.loadForm()
        agent.currentIndex = 0
        pick(kindId)
        open()
    }
    function pick(kindId) {
        engine.clearMessages()
        kind = kindId
        form.load(kindId, 0)
    }
    onClosed: form.clear()

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        RoundButton {
            objectName: "sheetBack"
            visible: root.kind !== ""
            enabled: !root.busy
            glyph: "chevron-left"
            accessibleName: qsTr("Back")
            onClicked: root.pick("")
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
        visible: root.kind === ""
        Layout.fillWidth: true
        spacing: Look.space2
        Skeleton {
            Layout.fillWidth: true
            Layout.preferredHeight: 160
            radius: Look.radiusRow
            visible: root.engine.kinds.length === 0 && root.engine.formError === ""
        }
        NoteCard {
            objectName: "kindsError"
            visible: root.engine.formError !== ""
            tone: "warning"
            glyph: "wifi-off"
            title: root.engine.formError
            buttonText: qsTr("Try again")
            onPressed: root.engine.loadForm()
        }
        Repeater {
            model: [{ title: qsTr("Easy setup"), advanced: false }, { title: qsTr("Advanced"), advanced: true }]
            ColumnLayout {
                id: group
                required property var modelData
                readonly property var list: root.engine.kinds.filter((k) => k.advanced === modelData.advanced)
                visible: list.length > 0
                Layout.fillWidth: true
                spacing: Look.space2
                TaosText {
                    text: group.modelData.title
                    font.pixelSize: Look.line
                    font.weight: Font.DemiBold
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                CardGroup {
                    Repeater {
                        model: group.list
                        CardRow {
                            id: row
                            objectName: "kindRow_" + modelData.id
                            required property var modelData
                            required property int index
                            first: index === 0
                            glyph: Kinds.glyph(modelData.id)
                            title: modelData.name
                            detail: modelData.description
                            PillButton {
                                objectName: "kind_" + row.modelData.id
                                big: true
                                text: qsTr("Choose")
                                accessibleName: qsTr("Choose %1").arg(row.modelData.name)
                                onClicked: root.pick(row.modelData.id)
                            }
                        }
                    }
                }
            }
        }
    }

    ColumnLayout {
        visible: root.kind !== ""
        Layout.fillWidth: true
        spacing: Look.space3
        FormField {
            Layout.fillWidth: true
            label: qsTr("Agent")
            help: root.engine.agentsFailed ? qsTr("The agents could not be read.")
                  : root.engine.agents.length === 0 ? qsTr("A channel needs an agent, and there is none yet.") : ""
            TaosCombo {
                id: agent
                objectName: "agent"
                Layout.fillWidth: true
                accessibleName: qsTr("Agent")
                textRole: "title"
                valueRole: "name"
                model: [{ name: "", title: qsTr("Choose an agent") }].concat(root.engine.agents)
                currentIndex: 0
            }
        }
        NoteCard {
            objectName: "replaces"
            visible: root.replaces
            tone: "warning"
            glyph: "alert"
            title: qsTr("This agent has this channel already")
            detail: qsTr("Adding it replaces what is saved, and switches it on.")
        }
        ChannelForm {
            id: form
            engine: root.engine
            ready: root.agentName !== ""
            submitText: root.replaces ? qsTr("Replace channel") : qsTr("Add channel")
            onCancelled: root.close()
            onSubmitted: (values, tokens) => root.engine.add(root.agentName, root.kind, values, tokens)
        }
    }

    Connections {
        target: root.engine
        function onDone(op, ok) { if (ok && op === "add") root.close() }
    }
}
