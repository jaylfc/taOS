// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Manage an agent's labels and create/delete labels for this person.
// Uses only the 10 fixed colour names supported by the controller.
FormSheet {
    id: root
    title: qsTr("Labels")
    boxName: "labelsSheet"
    boxWidth: 460

    property var dir: null
    property string agentId: ""
    property string agentTitle: ""
    property var selectedIds: []
    property string newColour: "teal"
    readonly property var colours: ["red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "brown", "grey"]

    function hasLabel(id) {
        return selectedIds.indexOf(id) >= 0
    }

    function toggleLabel(id) {
        if (!dir || agentId === "")
            return
        const next = []
        let found = false
        for (let i = 0; i < selectedIds.length; i++) {
            if (selectedIds[i] === id) {
                found = true
            } else {
                next.push(selectedIds[i])
            }
        }
        if (!found)
            next.push(id)
        selectedIds = next
        dir.setAgentLabels(agentId, next)
    }

    function createAndAttach() {
        const text = newField.text.trim()
        if (!dir || text === "")
            return
        dir.createLabel(text, newColour, agentId)
        newField.text = ""
    }

    onOpened: {
        newField.text = ""
        newColour = "teal"
        newField.forceActiveFocus()
    }

    TaosText {
        Layout.fillWidth: true
        text: root.agentTitle !== "" ? qsTr("Labels for %1").arg(root.agentTitle) : qsTr("Labels")
        font.pixelSize: Look.heading
        font.weight: Font.Bold
    }

    TaosText {
        objectName: "labelsError"
        visible: root.dir && root.dir.viewActionError !== ""
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: root.dir ? root.dir.viewActionError : ""
        color: Look.danger
        font.pixelSize: Look.small
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: Look.space1
        visible: root.dir && root.dir.allLabels.length > 0
        Repeater {
            model: root.dir ? root.dir.allLabels : []
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: Look.space2
                TaosCheck {
                    objectName: "labelCheck_" + modelData.text
                    checked: root.hasLabel(modelData.id)
                    text: ""
                    Accessible.name: modelData.text
                    onToggled: root.toggleLabel(modelData.id)
                }
                ColorLabel {
                    Layout.fillWidth: true
                    text: modelData.text
                    tone: modelData.tone || "grey"
                }
                RoundButton {
                    objectName: "labelDelete_" + modelData.text
                    glyph: "trash"
                    accessibleName: qsTr("Delete label %1").arg(modelData.text)
                    onClicked: root.dir.deleteLabel(modelData.id)
                }
            }
        }
    }

    TaosText {
        visible: !root.dir || root.dir.allLabels.length === 0
        Layout.fillWidth: true
        text: qsTr("No labels yet. Create one below.")
        color: Look.textSecondary
        font.pixelSize: Look.small
    }

    Rectangle {
        Layout.fillWidth: true
        height: 1
        color: Look.hairline
    }

    TaosText {
        Layout.fillWidth: true
        text: qsTr("Create label")
        font.pixelSize: Look.small
        font.weight: Font.DemiBold
        color: Look.textSecondary
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        TaosField {
            id: newField
            objectName: "newLabelField"
            Layout.fillWidth: true
            maximumLength: 16
            placeholderText: qsTr("Label name")
            Accessible.name: qsTr("New label name")
            onAccepted: root.createAndAttach()
        }
        PillButton {
            objectName: "newLabelCreate"
            big: true
            variant: "primary"
            text: qsTr("Add")
            enabled: newField.text.trim() !== ""
            onClicked: root.createAndAttach()
        }
    }

    Flow {
        Layout.fillWidth: true
        spacing: Look.space2
        Repeater {
            model: root.colours
            delegate: Rectangle {
                required property string modelData
                objectName: "labelColour_" + modelData
                width: 24
                height: 24
                radius: 12
                color: Look.hue(modelData)
                border.width: root.newColour === modelData ? 2 : 0
                border.color: Look.text
                Accessible.role: Accessible.RadioButton
                Accessible.name: modelData
                Accessible.checked: root.newColour === modelData
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.newColour = parent.modelData
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true }
        PillButton {
            objectName: "labelsDone"
            big: true
            text: qsTr("Done")
            onClicked: root.close()
        }
    }
}
