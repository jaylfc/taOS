// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// The actions on the selected file. Not built yet: the Files page does not use it while `ready` is false
// (FilesTab.qml says what a part gets).
Item {
    readonly property bool ready: false
    property var engine
    property var context
    property bool narrow: false
    property bool active: false
    property var entry
    property var menu

    // New folder action: Ctrl+Shift+N
    C.Button {
        id: newFolderButton
        visible: narrow && active
        objectName: "newFolderBtn"
        glyph: "plus"
        variant: "ghost"
        implicitWidth: Look.minHit; implicitHeight: Look.minHit
        accessibleName: qsTr("New folder")
        onClicked: {
            if (menu) menu.openAtCursor()
        }
    }

    // Delete action shows confirmation first
    C.Button {
        id: deleteButton
        visible: narrow && active
        objectName: "deleteBtn"
        glyph: "trash-can"
        variant: "ghost"
        implicitWidth: Look.minHit; implicitHeight: Look.minHit
        accessibleName: qsTr("Move to trash")
        onClicked: {
            if (menu) menu.openAtCursor()
        }
    }

    // Context menu button - shows the file menu on click or keyboard activation
    C.Button {
        id: menuButton
        visible: narrow && active
        objectName: "menuBtn"
        glyph: "ellipsis"
        variant: "ghost"
        implicitWidth: Look.minHit; implicitHeight: Look.minHit
        accessibleName: qsTr("File actions menu")
        onClicked: {
            if (menu) {
                menu.openAt(entry)
            }
        }
    }
}