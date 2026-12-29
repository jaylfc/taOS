// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The right-click menu of one line of the agents panel: the same actions, in words. The panel holds which line it is
// for and where the cursor is in it.
Rectangle {
    id: menu
    property var panel: null
    readonly property var row: panel ? panel.menuRow : null
    objectName: "agentsMenu"
    visible: row !== null
    width: 240
    height: items.implicitHeight + 12
    x: panel ? Math.max(8, Math.min(panel.width - width - 8, panel.menuAt.x)) : 0
    y: panel ? Math.max(8, Math.min(panel.height - height - 8, panel.menuAt.y)) : 0
    radius: Math.round(14 * Theme.radiusScale)
    color: Theme.raised
    border.width: 1
    border.color: Theme.hairline
    Accessible.role: Accessible.PopupMenu
    Accessible.name: row ? qsTr("Actions for %1").arg(row.title) : ""

    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; Accessible.ignored: true }
    Column {
        id: items
        x: 6; y: 6
        width: parent.width - 12
        Repeater {
            model: menu.row ? menu.panel.ids(menu.row) : []
            delegate: Rectangle {
                id: entry
                required property int index
                required property string modelData
                readonly property string label: menu.row ? menu.panel.word(modelData, menu.row.title) : ""
                objectName: "agentsMenu:" + modelData
                width: items.width
                height: 32
                radius: 8
                color: hit.containsMouse || menu.panel.menuIndex === index ? Theme.hover : "transparent"
                Accessible.role: Accessible.MenuItem
                Accessible.name: label
                Accessible.focusable: true
                Accessible.focused: menu.panel.menuIndex === index
                Accessible.onPressAction: menu.panel.choose(index)
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    x: 10
                    width: parent.width - 20
                    elide: Text.ElideRight
                    text: entry.label
                    textFormat: Text.PlainText
                    color: Theme.text
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize + 1
                    Accessible.ignored: true
                }
                MouseArea { id: hit; anchors.fill: parent; hoverEnabled: true; onClicked: menu.panel.choose(entry.index) }
            }
        }
    }
}
