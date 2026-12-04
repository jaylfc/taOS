// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Bar

// One battery of a device a plugin describes (a pod, a case, a headset): its name, a battery glyph and the level.
// A part that does not report (a closed case, a pod that is not connected) reads "Not available",
// never 0%.
Item {
    id: cell
    property string label: ""
    property int level: -1
    property bool charging: false
    readonly property bool known: level >= 0
    readonly property string fontFamily: Theme.fontStack
    implicitHeight: 46
    Accessible.role: Accessible.StaticText
    Accessible.name: !known ? qsTr("%1 battery, not available").arg(label)
                     : charging ? qsTr("%1 battery, %2 percent, charging").arg(label).arg(level) : qsTr("%1 battery, %2 percent").arg(label).arg(level)

    // Left-aligned, like every other row of the menu.
    Column {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4
        Text {
            text: cell.label
            textFormat: Text.PlainText
            color: Theme.textSecondary
            font.family: cell.fontFamily; font.pixelSize: 11; font.weight: Font.Medium
            Accessible.ignored: true
        }
        Row {
            spacing: 6
            BatteryIcon {
                visible: cell.known
                anchors.verticalCenter: parent.verticalCenter
                percent: cell.level
                charging: cell.charging
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: cell.known ? cell.level + "%" : qsTr("Not available")
                textFormat: Text.PlainText
                color: cell.known ? Theme.text : Theme.textSecondary  // tertiary measured 4.46:1 on the light panel
                font.family: cell.fontFamily
                font.pixelSize: cell.known ? 13 : 11
                font.weight: cell.known ? Font.DemiBold : Font.Normal
                font.features: { "tnum": 1 }
                Accessible.ignored: true
            }
            // Charging: the same bolt wherever a battery is shown charging.
            Shape {
                visible: cell.known && cell.charging
                objectName: "chargingGlyph"
                anchors.verticalCenter: parent.verticalCenter
                width: 8; height: 12
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: "transparent"; fillColor: Theme.accent
                    startX: 5; startY: 0
                    PathLine { x: 0; y: 7 }
                    PathLine { x: 3.5; y: 7 }
                    PathLine { x: 2.5; y: 12 }
                    PathLine { x: 8; y: 4.5 }
                    PathLine { x: 4.5; y: 4.5 }
                    PathLine { x: 5; y: 0 }
                }
            }
        }
    }
}
