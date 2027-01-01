// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The Organise menu for one agent, in exact design order:
// Rename, Add to group, Labels, Colour, Move up, Move down, Hide.
// Anchored under the Organise button on desktop, a bottom sheet on a phone.
C.Popup {
    id: root
    property Item anchor: null
    property bool canReorder: true
    property bool canGroup: true
    property string reorderReason: ""
    property bool canMoveUp: false
    property bool canMoveDown: false
    readonly property bool sheet: Look.phoneRoom(anchor ? anchor.Window.width : 0)
                                  || Look.isCompact(anchor ? anchor.Window.width : 0)
    signal renameRequested()
    signal groupRequested()
    signal labelsRequested()
    signal colourRequested()
    signal moveUpRequested()
    signal moveDownRequested()
    signal hideRequested()

    parent: sheet ? C.Overlay.overlay : anchor
    x: sheet || !anchor ? 0 : Math.min(0, anchor.width - width)
    y: sheet ? (parent ? parent.height - height : 0) : anchor ? anchor.height + 6 : 0
    width: sheet && parent ? parent.width : 230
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
        id: col
        objectName: "organiseMenu"
        width: root.availableWidth
        Accessible.role: Accessible.PopupMenu
        Accessible.name: qsTr("Organise")

        MenuChoice {
            id: renameChoice
            objectName: "organise_rename"
            width: parent.width
            choice: false
            glyph: "pencil"
            label: qsTr("Rename")
            onClicked: { root.close(); root.renameRequested() }
        }
        MenuChoice {
            objectName: "organise_group"
            width: parent.width
            choice: false
            glyph: "folder"
            label: qsTr("Add to group")
            enabled: root.canGroup
            onClicked: { root.close(); root.groupRequested() }
        }
        MenuChoice {
            objectName: "organise_labels"
            width: parent.width
            choice: false
            glyph: "tag"
            label: qsTr("Labels")
            onClicked: { root.close(); root.labelsRequested() }
        }
        MenuChoice {
            objectName: "organise_colour"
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
            objectName: "organise_moveUp"
            width: parent.width
            choice: false
            glyph: "arrow-up"
            label: qsTr("Move up")
            enabled: root.canReorder && root.canMoveUp
            onClicked: { root.close(); root.moveUpRequested() }
        }
        MenuChoice {
            objectName: "organise_moveDown"
            width: parent.width
            choice: false
            glyph: "arrow-down"
            label: qsTr("Move down")
            enabled: root.canReorder && root.canMoveDown
            onClicked: { root.close(); root.moveDownRequested() }
        }
        TaosText {
            objectName: "organiseReorderReason"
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
            objectName: "organise_hide"
            width: parent.width
            choice: false
            glyph: "eye-off"
            label: qsTr("Hide")
            onClicked: { root.close(); root.hideRequested() }
        }
    }
}
