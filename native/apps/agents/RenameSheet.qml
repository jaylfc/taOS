// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Rename an agent's shown name for this person only. Clearing the field resets
// back to the agent's own name.
FormSheet {
    id: root
    title: qsTr("Rename agent")
    boxName: "renameSheet"
    boxWidth: 420

    property var dir: null
    property string agentId: ""
    property string currentShownName: ""
    property string ownName: ""
    property string handle: ""
    readonly property string helperText: handle !== ""
        ? qsTr("Only changes how it is shown. %1 stays the same.").arg(handle.indexOf("@") === 0 ? handle : "@" + handle)
        : qsTr("Only changes how it is shown.")

    onOpened: {
        if (dir)
            dir.clearViewActionError()
        field.text = currentShownName
        field.forceActiveFocus()
        field.selectAll()
    }

    function saveName() {
        if (!dir || agentId === "")
            return
        const trimmed = field.text.trim()
        // Unchanged shown name: just close without sending a PATCH.
        if (trimmed === currentShownName) {
            close()
            return
        }
        // Typing the agent's own name clears the custom rename.
        dir.renameAgent(agentId, trimmed === ownName ? "" : trimmed)
        close()
    }

    function resetName() {
        if (!dir || agentId === "")
            return
        dir.renameAgent(agentId, "")
        close()
    }

    TaosText {
        Layout.fillWidth: true
        text: qsTr("Rename agent")
        font.pixelSize: Look.heading
        font.weight: Font.Bold
    }

    TaosField {
        id: field
        objectName: "renameField"
        Layout.fillWidth: true
        maximumLength: 40
        placeholderText: root.ownName
        Accessible.name: qsTr("Shown name")
        onAccepted: root.saveName()
    }

    TaosText {
        objectName: "renameHelper"
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: root.helperText
        color: Look.textSecondary
        font.pixelSize: Look.small
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        PillButton {
            objectName: "renameReset"
            big: true
            text: qsTr("Reset to original")
            enabled: root.currentShownName !== "" && root.currentShownName !== root.ownName
            onClicked: root.resetName()
        }
        Item { Layout.fillWidth: true }
        PillButton {
            objectName: "renameCancel"
            big: true
            text: qsTr("Cancel")
            onClicked: root.close()
        }
        PillButton {
            objectName: "renameSave"
            big: true
            variant: "primary"
            text: qsTr("Save")
            onClicked: root.saveName()
        }
    }
}
