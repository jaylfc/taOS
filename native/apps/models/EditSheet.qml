// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One field: a new key, another address, or priority. The provider is changed in place.
Sheet {
    id: root
    objectName: "editSheet"
    property var engine
    property string mode: "key"      // key | address | priority
    property var row: ({})
    readonly property bool isKey: mode === "key"
    readonly property bool isPriority: mode === "priority"

    busy: engine.busy === "key" || engine.busy === "address" || engine.busy === "priority"
    title: isPriority ? qsTr("Priority of %1").arg(row.title || "")
           : !isKey ? qsTr("Address of %1").arg(row.title || "")
           : row.keyState === "none" ? qsTr("Add a key to %1").arg(row.title || "")
                                     : qsTr("Replace the key of %1").arg(row.title || "")

    function ask(what, current) {
        engine.clearMessages()
        mode = what
        row = current
        field.text = isKey ? "" : (isPriority ? String(current.priority !== undefined ? current.priority : 99) : (current.url || ""))
        open()
    }
    function submit() {
        if (busy || field.text.trim() === "")
            return
        if (isKey) {
            engine.replaceKey(row.name, field.text)
            field.clear()
        } else if (isPriority) {
            const n = parseInt(field.text.trim(), 10)
            if (!isNaN(n) && n >= 1 && n <= 999)
                engine.setPriority(row.name, n)
        } else {
            engine.setUrl(row.name, field.text)
        }
    }
    onOpened: field.forceActiveFocus(Qt.TabFocusReason)
    // what went well stays said on the page; a problem left in the sheet goes with it
    onClosed: { field.clear(); if (engine.actionError !== "") engine.clearMessages() }

    Connections {
        target: root.engine
        function onDone(op, ok) {
            if (ok && (op === "key" || op === "address" || op === "priority"))
                root.close()
        }
    }

    TaosText {
        Layout.fillWidth: true
        text: root.title
        wrapMode: Text.Wrap
        font.pixelSize: Look.heading
        font.weight: Font.Bold
        Accessible.ignored: false
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    FormField {
        Layout.fillWidth: true
        label: root.isKey ? qsTr("Key") : (root.isPriority ? qsTr("Priority") : qsTr("Address"))
        help: root.isPriority
            ? qsTr("Order when several services can answer, lower goes first (1 to 999).")
            : (root.isKey && (root.row.keyShared || "") !== "" ? qsTr("%1 uses the same key and gets the new one too.").arg(root.row.keyShared) : "")
        TaosField {
            id: field
            objectName: "editField"
            Layout.fillWidth: true
            implicitHeight: Look.minHit
            accessibleName: root.isKey ? qsTr("Key") : (root.isPriority ? qsTr("Priority") : qsTr("Address"))
            enabled: !root.busy
            echoMode: root.isKey ? TextInput.Password : TextInput.Normal
            passwordMaskDelay: 0
            Accessible.passwordEdit: root.isKey
            inputMethodHints: root.isKey ? Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                                         : (root.isPriority ? Qt.ImhDigitsOnly
                                                            : Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase)
            onAccepted: root.submit()
        }
    }
    NoteCard {
        objectName: "editError"
        visible: root.engine.actionError !== ""
        tone: "danger"
        glyph: "alert"
        title: root.engine.actionError
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        Item { Layout.fillWidth: true }
        PillButton { objectName: "editCancel"; big: true; text: qsTr("Cancel"); enabled: !root.busy; onClicked: root.dismiss() }
        PillButton {
            objectName: "editAccept"
            big: true
            variant: "primary"
            text: root.busy ? qsTr("Saving...") : qsTr("Save")
            enabled: !root.busy && field.text.trim() !== ""
            onClicked: root.submit()
        }
    }
}
