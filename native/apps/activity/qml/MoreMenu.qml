// SPDX-License-Identifier: AGPL-3.0-or-later
// What the phone's "More" button offers.
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

C.Popup {
    id: menu
    property bool admin: false
    signal restart()
    signal refresh()
    padding: Look.space2
    focus: true
    onOpened: (admin ? restartItem : refreshItem).forceActiveFocus(Qt.TabFocusReason)
    background: Rectangle { radius: Look.radiusCard; color: Look.raised; border.width: 1; border.color: Look.glassStroke }
    contentItem: ColumnLayout {
        spacing: Look.space3
        PillButton {
            id: restartItem
            objectName: "menuRestart"
            Layout.fillWidth: true
            visible: menu.admin
            big: true
            glyph: "restart"
            text: qsTr("Restart AI services")
            onClicked: { menu.close(); menu.restart() }
        }
        PillButton {
            id: refreshItem
            objectName: "menuRefresh"
            Layout.fillWidth: true
            big: true
            glyph: "refresh"
            text: qsTr("Refresh")
            onClicked: { menu.close(); menu.refresh() }
        }
    }
}
