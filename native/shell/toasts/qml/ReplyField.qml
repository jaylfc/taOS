// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// The inline reply: one line and a round Send button. Enter sends, Escape gives up. It takes the keyboard focus as
// soon as it appears. The draft lives on the model (keyed by toastKey), so a new toast of the same app cannot wipe
// it and the field reopens with the text the person had typed.
FocusScope {
    id: f
    property string toastKey: ""
    property string placeholder: ""
    signal sent(string text)
    signal cancelled()

    implicitHeight: 40
    Accessible.role: Accessible.EditableText
    Accessible.name: placeholder.length ? placeholder : qsTr("Reply")
    Component.onCompleted: {
        // Restore the draft from the model (if any), then take focus.
        if (f.toastKey.length > 0) {
            const draft = Toasts.model.draft(f.toastKey)
            if (draft.length > 0)
                input.text = draft
        }
        input.forceActiveFocus()
    }

    function send() {
        if (input.text.trim().length === 0) return
        // Save the draft before sending (the model clears it on reply()).
        if (f.toastKey.length > 0)
            Toasts.model.setDraft(f.toastKey, input.text)
        f.sent(input.text)
    }

    Rectangle {
        id: pill
        width: parent.width - sendBtn.width - 6
        height: parent.height
        radius: height / 2
        color: Theme.hover
        border.width: input.activeFocus ? 2 : 1
        border.color: input.activeFocus ? Theme.focusRing : Theme.hairline
    }
    TextInput {
        id: input
        objectName: "replyText"
        anchors.left: pill.left
        anchors.right: pill.right
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        anchors.verticalCenter: pill.verticalCenter
        focus: true
        clip: true
        color: Theme.text
        selectionColor: Theme.selection
        selectedTextColor: Theme.text
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize + 1
        maximumLength: 2000
        onTextChanged: {
            // Keep the model's draft in sync as the person types (so a rebuild or re-group can read it).
            if (f.toastKey.length > 0)
                Toasts.model.setDraft(f.toastKey, input.text)
        }
        Keys.onReturnPressed: f.send()
        Keys.onEnterPressed: f.send()
        Keys.onEscapePressed: f.cancelled()
        Text {
            anchors.fill: parent
            verticalAlignment: Text.AlignVCenter
            visible: input.text.length === 0
            text: f.placeholder.length ? f.placeholder : qsTr("Reply")
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: Theme.textTertiary
            font: input.font
            Accessible.ignored: true
        }
    }
    ToastButton {
        id: sendBtn
        objectName: "replySend"
        anchors.right: parent.right
        size: 40
        glyph: "send"
        accessibleName: qsTr("Send")
        dim: input.text.trim().length === 0 // send() does nothing then; the press must not reach the card
        onActivated: f.send()
    }
}
