// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The status icons of running programs. Click runs the icon (or opens its menu where it has only a menu),
// right click or the Menu key opens the menu, middle click the secondary action. An icon that asks for
// attention has a dot. Names are plain text from the program, already cut.
Row {
    id: area
    property string outputName: ""
    readonly property var host: typeof StatusIcons !== "undefined" ? StatusIcons : null
    spacing: 2

    Repeater {
        model: area.host ? area.host.items : []
        delegate: Item {
            id: icon
            required property var modelData
            objectName: "statusIcon_" + modelData.id
            width: area.height >= 48 ? 48 : 28
            height: area.height
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: modelData.attention ? qsTr("%1, needs attention").arg(modelData.name) : modelData.name
            Accessible.description: modelData.description
            Accessible.onPressAction: icon.run()

            function point() { return icon.mapToGlobal(icon.width / 2, icon.height) }
            function run() {
                if (modelData.itemIsMenu && modelData.hasMenu) menu()
                else area.host.activate(modelData.id, point().x, point().y)
            }
            function menu() {
                if (!modelData.hasMenu) { area.host.contextMenu(modelData.id, point().x, point().y); return }
                area.host.openMenu(modelData.id)
                MenuHost.openStatus(area.outputName, icon.mapToItem(null, icon.width, 0).x, modelData.id)
            }
            Keys.onReturnPressed: run()
            Keys.onSpacePressed: run()
            Keys.onPressed: (event) => {
                if (event.key === Qt.Key_Menu || (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier))) {
                    event.accepted = true
                    icon.menu()
                }
            }

            Rectangle {
                anchors.centerIn: parent
                width: parent.width
                height: Math.min(parent.height - 8, 28)
                radius: Math.round(8 * Theme.radiusScale)
                color: mouse.pressed ? Theme.pressed : mouse.containsMouse || icon.activeFocus ? Theme.hover : "transparent"
            }
            Image {
                id: picture
                anchors.centerIn: parent
                width: 16
                height: 16
                sourceSize: Qt.size(32, 32)
                fillMode: Image.PreserveAspectFit
                cache: false
                // A "-symbolic" icon takes the bar's text colour.
                source: icon.modelData.symbolic
                    ? icon.modelData.icon.replace("statusicons/", "statusicons/tint-" + String(Theme.text).slice(1) + "/")
                    : icon.modelData.icon
            }
            // No picture: the first letter of the name.
            Text {
                anchors.centerIn: parent
                visible: icon.modelData.icon === ""
                text: icon.modelData.name.charAt(0).toUpperCase()
                textFormat: Text.PlainText
                color: Theme.text
                font.family: Theme.fontStack
                font.pixelSize: Theme.fontSize
                font.weight: Font.DemiBold
            }
            Rectangle {
                objectName: "attentionDot"
                visible: icon.modelData.attention
                width: 7
                height: 7
                radius: 4
                x: parent.width - width - 3
                y: (parent.height - 28) / 2 + 3
                color: Theme.accent
            }
            MouseArea {
                id: mouse
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                onClicked: (m) => {
                    if (m.button === Qt.RightButton) icon.menu()
                    else if (m.button === Qt.MiddleButton) area.host.secondaryActivate(icon.modelData.id, icon.point().x, icon.point().y)
                    else icon.run()
                }
            }
        }
    }
}
