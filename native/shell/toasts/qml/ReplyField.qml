// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// The inline reply: one line, Enter sends, Escape gives up. It takes the keyboard focus as soon as it appears.
// The draft lives on the model (keyed by toastKey), so a new toast of the same app cannot wipe it and the field
// reopens with the text the person had typed.
FocusScope {
    id: f
    property string toastKey: ""
    property string placeholder: ""
    signal sent(string text)
    signal cancelled()

    implicitHeight: 34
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
        anchors.fill: parent
        radius: height / 2
        color: Theme.surface
        border.width: input.activeFocus ? 2 : 1
        border.color: input.activeFocus ? Theme.focusRing : Theme.hairline
    }
    TextInput {
        id: input
        objectName: "replyText"
        anchors.left: parent.left
        anchors.right: sendBtn.left
        anchors.leftMargin: 14
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        focus: true
        clip: true
        color: Theme.text
        selectionColor: Theme.selection
        selectedTextColor: Theme.text
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize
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
    Rectangle {
        id: sendBtn
        objectName: "replySend"
        anchors.right: parent.right
        anchors.rightMargin: 3
        anchors.verticalCenter: parent.verticalCenter
        width: 28
        height: 28
        radius: 14
        readonly property bool ready: input.text.trim().length > 0
        color: ready ? (sendTap.pressed ? Theme.accentDim : Theme.accent) : Theme.raised
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Send reply")
        Accessible.onPressAction: f.send()
        // an arrow pointing up: the shaft and the head
        Rectangle { width: 2; height: 12; radius: 1; anchors.centerIn: parent; anchors.verticalCenterOffset: 1; color: sendBtn.ready ? Theme.accentText : Theme.textTertiary }
        Rectangle { width: 8; height: 2; radius: 1; x: 9; y: 10; rotation: -45; color: sendBtn.ready ? Theme.accentText : Theme.textTertiary }
        Rectangle { width: 8; height: 2; radius: 1; x: 11; y: 10; rotation: 45; color: sendBtn.ready ? Theme.accentText : Theme.textTertiary }
        MouseArea { id: sendTap; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: f.send() }
    }
}
