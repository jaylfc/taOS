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
    /// The lists engine, so a rename can go through it. The tab hands it over.
    property var engine: null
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

    /// True while the one rename editor is open. The tab uses it so Esc does not also leave the page.
    readonly property bool renameOpen: listEditor.visible

    /// Rename a list: F2, a double click, or the Rename button. Enter saves, Esc cancels. The editor keeps
    /// what was typed across a refresh and closes with one line only when the list is gone.
    function renameList(row) {
        if (!row || root.engine === null || root.engine === undefined)
            return
        listEditor.loadList(row)
        listEditor.open()
    }

    function railOnScreen() {
        let item = root
        while (item) {
            if (!item.visible)
                return false
            item = item.parent
        }
        return true
    }

    EntryDetails {
        id: listEditor
        objectName: "listEditor"
        engine: root.engine
        narrow: root.narrow
        onEditClosed: {
            if (!root.railOnScreen())
                return
            const id = listEditor.listId
            for (let i = 0; i < root.count; ++i) {
                const it = root.itemAtIndex(i)
                if (it && it.objectName === "listRow-" + id) {
                    root.currentIndex = i
                    it.forceActiveFocus()
                    return
                }
            }
        }
    }

    Connections {
        target: root.engine
        function onListsChanged() {
            if (!listEditor.visible || listEditor.listId === "")
                return
            const rows = root.engine.lists
            for (let i = 0; i < rows.length; ++i)
                if (rows[i].id === listEditor.listId)
                    return
            listEditor.dismissBecauseGone = true
            listEditor.close()
        }
    }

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
        Keys.onPressed: function (event) { if (event.key === Qt.Key_F2) { event.accepted = true; root.renameList(modelData) } }
        onDoubleClicked: root.renameList(modelData)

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
