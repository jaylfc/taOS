// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The Organise menu for one agent: Rename, Labels, Hide. Anchored under the
// Organise button on desktop, a bottom sheet on a phone.
C.Popup {
    id: root
    property Item anchor: null
    readonly property bool sheet: Look.phoneRoom(anchor ? anchor.Window.width : 0)
                                  || Look.isCompact(anchor ? anchor.Window.width : 0)
    signal renameRequested()
    signal labelsRequested()
    signal hideRequested()

    parent: sheet ? C.Overlay.overlay : anchor
    x: sheet || !anchor ? 0 : Math.min(0, anchor.width - width)
    y: sheet ? (parent ? parent.height - height : 0) : anchor ? anchor.height + 6 : 0
    width: sheet && parent ? parent.width : 200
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
            objectName: "organise_labels"
            width: parent.width
            choice: false
            glyph: "tag"
            label: qsTr("Labels")
            onClicked: { root.close(); root.labelsRequested() }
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
