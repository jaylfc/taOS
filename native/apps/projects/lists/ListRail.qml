// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The rail of lists: each list with how many of its entries are still open. Up and Down move, Enter opens,
// Delete asks to delete the list the keyboard is on.
ListView {
    id: root
    property string selectedId: ""
    property bool narrow: false
    /// On a wide window the chosen list is marked; on a phone the rail is a page of its own.
    property bool markSelected: true
    signal picked(string listId)
    signal deleteAsked(string listId)

    clip: true
    spacing: Look.space1
    boundsBehavior: Flickable.StopAtBounds
    keyNavigationEnabled: true
    highlightMoveDuration: 0
    C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Lists")

    delegate: C.ItemDelegate {
        id: listRow
        required property var modelData
        required property int index
        width: ListView.view.width
        objectName: "listRow-" + modelData.id
        readonly property string countText: modelData.countText !== undefined ? modelData.countText : ""
        readonly property string listTitle: modelData.title !== "" ? modelData.title : qsTr("Untitled list")
        readonly property bool chosen: root.markSelected && root.selectedId === modelData.id
        height: Math.max(root.narrow ? Look.minHit : 40, titleText.implicitHeight + 2 * Look.space2)
        padding: 0
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.role: Accessible.ListItem
        Accessible.name: listRow.countText === "" ? listRow.listTitle
                         : qsTr("%1, %2 open").arg(listRow.listTitle).arg(listRow.countText)
        onClicked: { listRow.forceActiveFocus(); root.picked(modelData.id) }
        Keys.onReturnPressed: root.picked(modelData.id)
        Keys.onEnterPressed: root.picked(modelData.id)
        Keys.onDeletePressed: root.deleteAsked(modelData.id)

        background: Rectangle {
            radius: Look.radiusControl
            color: listRow.chosen ? Look.selection : listRow.down ? Look.pressed : listRow.hovered ? Look.hover : "transparent"
            border.width: listRow.visualFocus ? 2 : 0
            border.color: Look.focusRing
        }
        contentItem: RowLayout {
            spacing: Look.space2
            Glyph {
                Layout.leftMargin: Look.space3
                name: "checks"
                size: 16
                color: listRow.chosen ? Look.text : Look.textSecondary
            }
            TaosText {
                id: titleText
                Layout.fillWidth: true
                text: listRow.listTitle
                font.pixelSize: Look.body
                font.weight: listRow.chosen ? Font.DemiBold : Font.Normal
                color: Look.text
                elide: Text.ElideRight
            }
            TaosText {
                Layout.rightMargin: Look.space3
                // unknown stays blank rather than reading as zero
                text: listRow.countText
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
            Glyph {
                visible: root.narrow
                Layout.rightMargin: Look.space2
                name: "chevron-right"
                size: 16
                color: Look.textTertiary
            }
        }
    }
}
