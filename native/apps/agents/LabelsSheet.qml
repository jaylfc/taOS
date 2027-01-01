// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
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
    readonly property var selectedIds: (root.dir && root.agentId !== "")
        ? (function () { root.dir.revision; return root.dir.agentLabelIds(root.agentId) })()
        : []
    readonly property bool atLimit: selectedIds.length >= 5
    property string newColour: "teal"
    property int pendingDeleteId: 0
    property string pendingDeleteText: ""
    property int pendingDeleteCount: 0
    readonly property bool touch: Look.phoneRoom(parent ? parent.width : 0) || Look.isCompact(parent ? parent.width : 0)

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
        if (!found) {
            if (next.length >= 5)
                return
            next.push(id)
        }
        dir.setAgentLabels(agentId, next)
    }

    function createAndAttach() {
        const text = newField.text.trim()
        if (!dir || text === "")
            return
        const attach = root.atLimit ? "" : agentId
        dir.createLabel(text, newColour, attach)
        newField.text = ""
    }

    function askDelete(label) {
        pendingDeleteId = label.id
        pendingDeleteText = label.text
        pendingDeleteCount = dir ? dir.labelUsageCount(label.id) : 0
        deleteConfirm.open()
    }

    onOpened: {
        if (dir)
            dir.clearViewActionError()
        newField.text = ""
        newColour = "teal"
        newField.forceActiveFocus()
    }

    ConfirmSheet {
        id: deleteConfirm
        objectName: "deleteLabelConfirm"
        z: 100
        title: qsTr("Delete label %1?").arg(root.pendingDeleteText)
        detail: root.pendingDeleteCount === 1
            ? qsTr("It comes off 1 agent.")
            : qsTr("It comes off %1 agents.").arg(root.pendingDeleteCount)
        confirmText: qsTr("Delete")
        destructive: true
        onAccepted: {
            if (root.dir && root.pendingDeleteId > 0)
                root.dir.deleteLabel(root.pendingDeleteId)
            close()
        }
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

    TaosText {
        objectName: "labelsLimitNote"
        visible: root.atLimit
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: qsTr("At most 5 labels per agent.")
        color: Look.textSecondary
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
                readonly property bool isTicked: root.hasLabel(modelData.id)
                Layout.fillWidth: true
                spacing: Look.space2
                TaosCheck {
                    objectName: "labelCheck_" + modelData.text
                    checked: isTicked
                    enabled: isTicked || !root.atLimit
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
                    onClicked: root.askDelete(modelData)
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

    ColourSwatches {
        Layout.fillWidth: true
        selectedColour: root.newColour
        objectNamePrefix: "labelColour_"
        touch: root.touch
        onPicked: (c) => root.newColour = c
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
