// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// What a kind of channel asks for. A token is typed into a hidden field, handed
// over once and cleared; a saved one can only be named, never shown.
ColumnLayout {
    id: root
    objectName: "channelForm"
    property var engine
    property string kind: ""
    property int channelId: 0
    property string submitText: ""
    property bool ready: true
    property var fields: []
    /// A member cannot fill in a secret, so a kind that needs a new one is closed to them.
    readonly property bool needsAdmin: !engine.canSaveTokens
        && fields.some((f) => f.type === "secret" && f.required && !f.saved)
    signal cancelled()
    signal submitted(var values, var tokens)
    Layout.fillWidth: true
    spacing: Look.space3

    function load(kindId, id) {
        channelId = id
        kind = kindId
        fields = [] // drops the controls, and anything typed into them
        if (kindId !== "")
            fields = engine.form(kindId, id)
    }
    function clear() { fields = [] }
    function submit() {
        if (!ready || needsAdmin || engine.busy !== "")
            return
        const values = {}
        const tokens = {}
        for (let i = 0; i < inputs.count; i++) {
            const item = inputs.itemAt(i)
            if (item.token !== "")
                tokens[item.modelData.name] = item.token
            else
                values[item.modelData.name] = item.value
        }
        submitted(values, tokens)
    }

    Repeater {
        id: inputs
        model: root.fields
        ColumnLayout {
            id: entry
            required property var modelData
            readonly property bool secret: modelData.type === "secret"
            readonly property bool pick: secret && root.engine.canSaveTokens
            readonly property bool typing: pick && choice.currentValue === "new"
            readonly property string token: typing ? hidden.text : ""
            readonly property string value: !secret ? plain.text
                : !pick || typing || choice.currentValue === "keep" ? "" : choice.currentValue
            readonly property var choices: {
                const out = []
                if (modelData.saved)
                    out.push({ id: "keep", title: modelData.savedName
                               ? qsTr("Keep %1").arg(modelData.savedName) : qsTr("Keep what is saved") })
                out.push({ id: "new", title: qsTr("Type a new one") })
                for (const n of root.engine.secretNames)
                    if (n !== modelData.savedName)
                        out.push({ id: n, title: qsTr("Saved secret %1").arg(n) })
                return out
            }
            Layout.fillWidth: true
            spacing: Look.space2

            FormField {
                Layout.fillWidth: true
                label: entry.modelData.required ? entry.modelData.label : qsTr("%1 (optional)").arg(entry.modelData.label)
                help: !entry.secret && entry.modelData.saved && entry.modelData.value === ""
                        ? qsTr("Set, not shown. Leave empty to keep it.")
                      : !entry.secret && entry.modelData.hidden ? qsTr("Hidden, because it can hold a key.") : ""
                TaosCombo {
                    id: choice
                    objectName: "choice_" + entry.modelData.name
                    Layout.fillWidth: true
                    visible: entry.pick
                    accessibleName: entry.modelData.label
                    textRole: "title"
                    valueRole: "id"
                    model: entry.choices
                    currentIndex: 0
                }
                TaosText {
                    objectName: "adminOnly_" + entry.modelData.name
                    Layout.fillWidth: true
                    visible: entry.secret && !entry.pick
                    text: entry.modelData.saved ? qsTr("Saved. Only an administrator can change it.")
                                                : qsTr("Only an administrator can set this.")
                    wrapMode: Text.Wrap
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.StaticText
                    Accessible.name: entry.modelData.label + ": " + text
                }
                TaosField {
                    id: plain
                    objectName: "field_" + entry.modelData.name
                    Layout.fillWidth: true
                    visible: !entry.secret
                    accessibleName: entry.modelData.label
                    text: entry.modelData.value
                    echoMode: entry.modelData.hidden ? TextInput.Password : TextInput.Normal
                    inputMethodHints: entry.modelData.hidden ? Qt.ImhSensitiveData | Qt.ImhNoPredictiveText : Qt.ImhNone
                    onAccepted: root.submit()
                }
                TaosField {
                    id: hidden
                    objectName: "token_" + entry.modelData.name
                    Layout.fillWidth: true
                    visible: entry.typing
                    // two 32 px controls need this much between them for a finger
                    Layout.topMargin: Look.isCompact(Window.width) ? Look.space3 : Look.space2
                    accessibleName: qsTr("New %1").arg(entry.modelData.label)
                    placeholderText: entry.modelData.name === "email_secret" ? qsTr("username:password, never shown again")
                                     : qsTr("Paste it here. It is never shown again.")
                    echoMode: TextInput.Password
                    inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                    onAccepted: root.submit()
                }
            }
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
            enabled: root.ready && !root.needsAdmin && root.engine.busy === ""
            text: root.engine.busy === "add" || root.engine.busy === "save" ? qsTr("Saving...") : root.submitText
            onClicked: root.submit()
        }
    }
}
