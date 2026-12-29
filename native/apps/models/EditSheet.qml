// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One field: a new key, another address, or priority. The provider is changed in place.
FormSheet {
    id: root
    objectName: "editSheet"
    property var engine
    property string mode: "key"      // key | address | priority
    property var row: ({})
    property bool everyone: false    // write over a key that others use too
    property string invalid: ""      // why what is typed cannot be sent
    readonly property bool sharedKey: isKey && (row.keyShared || "") !== ""
    readonly property bool isKey: mode === "key"
    readonly property bool isPriority: mode === "priority"

    busy: engine.busy === "key" || engine.busy === "address" || engine.busy === "priority"
    title: isPriority ? qsTr("Priority of %1").arg(row.title || "")
           : !isKey ? qsTr("Address of %1").arg(row.title || "")
           : row.keyState === "none" ? qsTr("Add a key to %1").arg(row.title || "")
                                     : qsTr("Replace the key of %1").arg(row.title || "")

    function ask(what, current) {
        engine.clearMessages()
        everyone = false
        invalid = ""
        mode = what
        row = current
        field.text = isKey ? "" : (isPriority ? String(current.priority !== undefined ? current.priority : 99) : (current.url || ""))
        open()
    }
    function submit() {
        if (busy || (!isPriority && field.text.trim() === ""))
            return
        if (isKey) {
            engine.replaceKey(row.name, field.text, sharedKey && everyone)
            field.clear()
        } else if (isPriority) {
            const typed = field.text.trim()
            const n = /^[0-9]+$/.test(typed) ? Number(typed) : 0
            if (n >= 1 && n <= 999) {
                engine.setPriority(row.name, n)
            } else {
                engine.clearMessages()
                invalid = qsTr("Enter a number between 1 and 999.")
            }
        } else {
            engine.setUrl(row.name, field.text)
        }
    }
    onOpened: field.forceActiveFocus(Qt.TabFocusReason)
    // what went well stays said on the page; a problem left in the sheet goes with it
    onClosed: { field.clear(); if (engine.actionError !== "") engine.clearMessages() }

    Connections {
        target: root.engine
        // another provider is shown now: this box was about the one before
        function onChanged() {
            if (root.visible && root.engine.busy === "" && root.engine.selected !== root.row.name)
                root.close()
        }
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
            : !root.sharedKey ? ""
            : root.everyone ? qsTr("Also used by %1. They all get the new key.").arg(root.row.keyShared)
            : qsTr("Also used by %1. Only %2 gets the new key.").arg(root.row.keyShared).arg(root.row.title || "")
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
            onTextChanged: root.invalid = ""
        }
    }
    CardGroup {
        color: Look.control // one step above the sheet
        visible: root.sharedKey
        CardRow {
            first: true
            title: qsTr("Change it for them too")
            detail: qsTr("Writes over the shared key")
            TaosSwitch {
                objectName: "keyEveryone"
                checked: root.everyone
                enabled: !root.busy
                label: qsTr("Change the key for %1 too").arg(root.row.keyShared || "")
                onFlipped: (on) => root.everyone = on
            }
        }
    }
    NoteCard {
        objectName: "editError"
        visible: title !== ""
        tone: "danger"
        glyph: "alert"
        title: root.invalid !== "" ? root.invalid : root.engine.actionError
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
            enabled: !root.busy && (root.isPriority || field.text.trim() !== "")
            onClicked: root.submit()
        }
    }
}
