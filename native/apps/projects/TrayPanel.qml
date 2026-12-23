// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The cards the board does not list: quarantined (they failed) and parked (set aside). A card released from
// quarantine goes back to Ready.
C.Popup {
    id: root
    required property var engine
    property bool sheet: false
    property string cursorId: ""
    signal menuAt(string id, var item)
    objectName: "trayPanel"
    modal: true
    dim: true
    focus: true
    padding: 12
    width: sheet && parent ? parent.width : Math.min(560, parent ? parent.width - 40 : 560)
    height: Math.min(parent ? parent.height * (sheet ? 0.8 : 0.7) : 480, 560)
    x: sheet ? 0 : (parent ? (parent.width - width) / 2 : 0)
    y: sheet && parent ? parent.height - height : (parent ? (parent.height - height) / 2 : 0)
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle { radius: sheet ? 16 : Look.radiusCard; color: Look.ground; border.width: 1; border.color: Look.hairline }
    contentItem: Loader {
        active: root.visible
        sourceComponent: trayContent
    }
    Component { id: trayContent; ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            TaosText { text: qsTr("Needs attention"); font.pixelSize: Look.title; font.weight: Font.DemiBold
                       Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            TaosText { text: qsTr("%1 quarantined, %2 parked").arg(root.engine.quarantinedCount).arg(root.engine.parkedCount)
                       color: Look.textSecondary; font.pixelSize: Look.body }
            Item { Layout.fillWidth: true }
            TaosButton { glyph: "x"; variant: "ghost"; compact: true; accessibleName: qsTr("Close"); onClicked: root.close() }
        }
        TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.textSecondary; font.pixelSize: Look.small
                   text: qsTr("Quarantined cards failed more than once and were taken off the board. Release one to put it back in Ready.") }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 8
            model: root.engine.trayModel
            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.isCompact(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded }
            delegate: BoardTile {
                width: (ListView.view ? ListView.view.width : 300) - (Look.phoneRoom(Window.width) ? 10 : 0)   // room beside the scroll bar
                engine: root.engine
                sheetMode: root.sheet
                cursorId: root.cursorId
                onMenuAt: (id, item) => root.menuAt(id, item)
            }
            EmptyState { anchors.centerIn: parent; visible: root.engine.trayCount === 0; glyph: "check-circle"; title: qsTr("Nothing needs attention") }
        }
    }
    }
}
