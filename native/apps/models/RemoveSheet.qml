// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Asks before a provider is removed. Deleting its saved key is a second choice, off at the start.
ConfirmSheet {
    id: root
    objectName: "removeSheet"
    property var engine
    property var row: ({})
    property bool deleteKey: false
    readonly property bool ownKey: row.keyState === "stored" && row.keyShared === ""

    title: qsTr("Remove %1?").arg(row.title || "")
    detail: row.removeWords || ""
    confirmText: qsTr("Remove")
    destructive: true
    busy: engine.busy === "remove"

    function ask(current) {
        engine.clearMessages()
        row = current
        errorText = ""
        deleteKey = false
        open()
    }
    onAccepted: engine.remove(row.name, ownKey && deleteKey)

    Connections {
        target: root.engine
        // the agents may answer after the sheet is up: say the new words
        function onChanged() {
            // not `opened`: that turns true only once the sheet has arrived, and the answer can be quicker
            if (root.visible && root.engine.current.name === root.row.name)
                root.row = root.engine.current
            // another provider is shown now: the question was about the one before
            else if (root.visible && root.engine.busy === "" && root.engine.selected !== root.row.name)
                root.close()
        }
        function onDone(op, ok) {
            if (op !== "remove")
                return
            if (ok)
                root.close()
            else
                root.errorText = root.engine.actionError
        }
    }

    extras: [
        CardGroup {
            color: Look.control // one step above the sheet
            visible: root.ownKey
            CardRow {
                first: true
                glyph: "key"
                title: qsTr("Delete the saved key too")
                detail: qsTr("Otherwise it stays in Secrets")
                TaosSwitch {
                    objectName: "deleteKey"
                    checked: root.deleteKey
                    onFlipped: (on) => root.deleteKey = on
                    enabled: !root.busy
                    label: qsTr("Delete the saved key too")
                }
            }
        },
        TaosText {
            Layout.fillWidth: true
            visible: root.row.keyState === "stored" && !root.ownKey
            text: qsTr("%1 uses the same key, so the key stays.").arg(root.row.keyShared || "")
            wrapMode: Text.Wrap
            color: Look.textSecondary
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    ]
}
