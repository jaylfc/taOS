// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// Organise menu for a group heading: Rename, Colour, Move up, Move down, Delete group.
// Popup under its button on desktop, bottom sheet on phone.
C.Popup {
    id: root
    property Item anchor: null
    property bool canReorder: true
    property string reorderReason: ""
    property bool canMoveUp: false
    property bool canMoveDown: false
    readonly property bool sheet: Look.phoneRoom(anchor ? anchor.Window.width : 0)
                                  || Look.isCompact(anchor ? anchor.Window.width : 0)
    signal renameRequested()
    signal colourRequested()
    signal moveUpRequested()
    signal moveDownRequested()
    signal deleteRequested()

    parent: sheet ? C.Overlay.overlay : (anchor || C.Overlay.overlay)
    x: sheet || !anchor ? 0 : Math.max(-180, anchor.width - width)
    y: sheet ? (parent ? parent.height - height : 0) : anchor ? anchor.height + 4 : 0
    width: sheet && parent ? parent.width : 220
    padding: 6
    margins: sheet ? 0 : 8
    modal: sheet
    dim: sheet
    focus: true
    closePolicy: C.Popup.CloseOnEscape | (sheet ? C.Popup.CloseOnPressOutside : C.Popup.CloseOnPressOutsideParent)
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast } }

    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: Look.radiusCard
        color: Look.raised
        border.width: 1
        border.color: Look.hairline
    }

    onOpened: renameChoice.forceActiveFocus(Qt.PopupFocusReason)

    contentItem: Column {
        objectName: "groupMenu"
        width: root.availableWidth
        Accessible.role: Accessible.PopupMenu
        Accessible.name: qsTr("Group options")

        MenuChoice {
            id: renameChoice
            objectName: "groupMenu_rename"
            width: parent.width
            choice: false
            glyph: "pencil"
            label: qsTr("Rename")
            onClicked: { root.close(); root.renameRequested() }
        }
        MenuChoice {
            objectName: "groupMenu_colour"
            width: parent.width
            choice: false
            glyph: "palette"
            label: qsTr("Colour")
            onClicked: { root.close(); root.colourRequested() }
        }
        Item {
            width: parent.width; height: 9
            Rectangle { anchors.centerIn: parent; width: parent.width - 16; height: 1; color: Look.hairline }
        }
        MenuChoice {
            objectName: "groupMenu_moveUp"
            width: parent.width
            choice: false
            glyph: "arrow-up"
            label: qsTr("Move up")
            enabled: root.canReorder && root.canMoveUp
            onClicked: { root.close(); root.moveUpRequested() }
        }
        MenuChoice {
            objectName: "groupMenu_moveDown"
            width: parent.width
            choice: false
            glyph: "arrow-down"
            label: qsTr("Move down")
            enabled: root.canReorder && root.canMoveDown
            onClicked: { root.close(); root.moveDownRequested() }
        }
        TaosText {
            objectName: "groupReorderReason"
            visible: !root.canReorder && root.reorderReason !== ""
            width: parent.width - 16
            x: 8
            wrapMode: Text.Wrap
            text: root.reorderReason
            font.pixelSize: Look.caption
            color: Look.textTertiary
        }
        Item {
            width: parent.width; height: 9
            Rectangle { anchors.centerIn: parent; width: parent.width - 16; height: 1; color: Look.hairline }
        }
        MenuChoice {
            objectName: "groupMenu_delete"
            width: parent.width
            choice: false
            glyph: "trash"
            label: qsTr("Delete group")
            onClicked: { root.close(); root.deleteRequested() }
        }
    }
}
