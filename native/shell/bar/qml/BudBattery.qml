// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One battery of a pair of AirPods (left, right, case): its name, a battery glyph and the level.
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
    Accessible.name: qsTr("%1 battery, %2").arg(label).arg(AirPods.batteryWords(level, charging))

    Column {
        anchors.centerIn: parent
        spacing: 4
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: cell.label
            color: Theme.textSecondary
            font.family: cell.fontFamily; font.pixelSize: 11; font.weight: Font.Medium
            Accessible.ignored: true
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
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
                color: cell.known ? Theme.text : Theme.textSecondary  // tertiary measured 4.46:1 on the light panel
                font.family: cell.fontFamily
                font.pixelSize: cell.known ? 13 : 11
                font.weight: cell.known ? Font.DemiBold : Font.Normal
                font.features: { "tnum": 1 }
                Accessible.ignored: true
            }
        }
    }
}
