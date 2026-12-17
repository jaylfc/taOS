// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.DesktopIcons

// Rename in place. The name is selected without its extension; Enter or a click elsewhere keeps it, Escape cancels.
// A refused name (it exists, it has a "/") stays open with the reason under it, read out to a screen reader.
Item {
    id: field
    required property var desktop
    required property string key
    required property string name
    required property string kind
    property string error: ""
    // hugs the name as it is typed (as Finder's field does), from the cell's width up to a wrap width
    width: Math.round(Math.min(Math.max(typed.advanceWidth + 20, Desk.cellWidth - 8), Desk.cellWidth + 72))
    TextMetrics { id: typed; font: edit.font; text: edit.text + "W" }
    height: box.height + (error !== "" ? hint.height + 6 : 0)

    function stem(n) {
        if (field.kind === "folder" || field.kind === "launcher") return n.length
        const dot = n.lastIndexOf(".")
        return dot > 0 ? dot : n.length
    }
    // `refocus`: hand the keys back to the desktop (Enter); false when focus is already leaving (a click elsewhere).
    function commit(refocus) {
        if (!visible) return
        const reason = edit.text === field.name ? "" : Desk.rename(field.key, edit.text)
        if (reason !== "") { field.error = reason; return }
        field.error = ""
        field.desktop.renaming = ""
        if (refocus) field.desktop.takeKeys()
    }
    function cancel() { field.error = ""; field.desktop.renaming = ""; field.desktop.takeKeys() }

    onVisibleChanged: {
        if (!visible) return
        edit.text = field.name
        field.error = ""
        edit.forceActiveFocus()
        edit.select(0, stem(field.name))
    }

    Rectangle {
        id: box
        width: parent.width
        height: edit.contentHeight + 10
        radius: Theme.radius(5)
        color: Theme.raised
        border.width: 1
        border.color: field.error !== "" ? Theme.danger : Theme.accent
        TextEdit {
            id: edit
            objectName: "desktop-rename"
            x: 6
            y: 5
            width: parent.width - 12
            wrapMode: TextEdit.Wrap
            horizontalAlignment: TextEdit.AlignHCenter
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.accentText
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
            font.weight: Font.Medium
            selectByMouse: true
            Accessible.role: Accessible.EditableText
            Accessible.name: qsTr("New name for %1").arg(field.name)
            Accessible.description: field.error
            Keys.onReturnPressed: (e) => { field.commit(true); e.accepted = true }
            Keys.onEnterPressed: (e) => { field.commit(true); e.accepted = true }
            Keys.onEscapePressed: (e) => { field.cancel(); e.accepted = true }
            Keys.onTabPressed: (e) => { field.commit(true); e.accepted = true }
            onTextChanged: if (field.error !== "") field.error = ""
            onActiveFocusChanged: if (!activeFocus && field.visible) field.commit(false)
        }
    }
    Rectangle {
        id: hint
        visible: field.error !== ""
        y: box.height + 6
        width: parent.width
        height: hintText.contentHeight + 10
        radius: Theme.radius(6)
        color: Theme.raised
        border.width: 1
        border.color: Theme.glassStroke
        Text {
            id: hintText
            x: 6
            y: 5
            width: parent.width - 12
            wrapMode: Text.Wrap
            text: field.error
            color: Theme.danger
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 2
            Accessible.role: Accessible.AlertMessage
            Accessible.name: field.error
        }
    }
}
