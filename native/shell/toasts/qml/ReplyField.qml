// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// The inline reply: one line and, for a message, a round Send button. Enter sends, Escape gives up. It takes the
// keyboard focus as soon as it appears. The draft lives on the model (keyed by toastKey), so a new toast of the same
// app cannot wipe it and the field reopens with the text the person had typed.
//
// A question of a controller takes no Send button: its answers are the tick and the cross, which stay visible while
// the field is open. `noteOnly` is true for such a question, the field then takes the whole width, Enter only keeps
// the text and moves the focus to the tick without pressing it, and Escape gives up. The accessible name says "Add a
// note" rather than "Reply".
FocusScope {
    id: f
    property string toastKey: ""
    property string placeholder: ""
    property bool noteOnly: false // a question: no Send, the tick and the cross answer it
    property Item tickButton: null // the question's tick, from the toast, so Enter can move the focus to it
    signal sent(string text)
    signal cancelled()

    implicitHeight: 40
    Accessible.role: Accessible.EditableText
    Accessible.name: f.noteOnly ? qsTr("Add a note") : (placeholder.length ? placeholder : qsTr("Reply"))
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
        if (f.noteOnly)
            return // a question answers with the tick or the cross, never with the note alone
        if (input.text.trim().length === 0) return
        // Save the draft before sending (the model clears it on reply()).
        if (f.toastKey.length > 0)
            Toasts.model.setDraft(f.toastKey, input.text)
        f.sent(input.text)
    }

    function tick() {
        // Enter on a question keeps the note and moves the focus to the tick, without pressing it.
        if (f.tickButton)
            f.tickButton.forceActiveFocus()
    }

    Rectangle {
        id: pill
        objectName: "replyBox"
        width: parent.width - (f.noteOnly ? 0 : sendBtn.width + 6)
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
        Keys.onReturnPressed: f.noteOnly ? f.tick() : f.send()
        Keys.onEnterPressed: f.noteOnly ? f.tick() : f.send()
        Keys.onEscapePressed: f.cancelled()
        // A refused question opens this field again without taking the keyboard from the window the person is in by
        // then; a press on the field asks for it.
        TapHandler { onPressedChanged: if (pressed) Toasts.requestKeyboard(true) }
        Text {
            anchors.fill: parent
            verticalAlignment: Text.AlignVCenter
            visible: input.text.length === 0
            text: f.placeholder.length ? f.placeholder : f.noteOnly ? qsTr("Add a note") : qsTr("Reply")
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
        visible: !f.noteOnly
        anchors.right: parent.right
        size: 40
        glyph: "send"
        accessibleName: qsTr("Send")
        dim: input.text.trim().length === 0 // send() does nothing then; the press must not reach the card
        onActivated: f.send()
    }
}
