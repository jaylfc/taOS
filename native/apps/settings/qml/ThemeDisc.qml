// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Apps 1.0

// A colour theme: a disc split along a slant between its own ground and accent, with its name under it.
FocusScope {
    id: disc
    property var theme: ({ name: "", description: "", swatches: ["transparent", "transparent", "transparent"], current: false })
    property string kind: ""   // read out before the name when a page has more than one row of discs
    signal chose()
    width: 72   // "Workbench" in one piece, also in the heavier letters of the one in use
    implicitHeight: 44 + label.implicitHeight
    height: implicitHeight
    activeFocusOnTab: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: kind ? kind + ": " + theme.name : theme.name
    Accessible.description: theme.description
    Accessible.checked: theme.current
    Accessible.onPressAction: chose()
    Keys.onReturnPressed: chose()
    Keys.onSpacePressed: chose()

    component Half: ShapePath {
        property real from: 0
        strokeWidth: -1
        PathAngleArc { centerX: 15; centerY: 15; radiusX: 15; radiusY: 15; startAngle: from; sweepAngle: 180 }
    }
    Item {
        x: Math.round((parent.width - width) / 2)
        y: 4
        width: 30; height: 30
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            Half { from: 135; fillColor: disc.theme.swatches[0] }
            Half { from: -45; fillColor: disc.theme.swatches[2] }
        }
        Rectangle { anchors.fill: parent; radius: 15; color: "transparent"; border.width: 1; border.color: Look.hairline }
        Rectangle {
            anchors { fill: parent; margins: -4 }
            radius: 19
            color: "transparent"
            border.width: disc.theme.current ? 2 : 0
            border.color: Look.accent
        }
        Rectangle {
            anchors { fill: parent; margins: -7 }
            radius: 22
            color: "transparent"
            border.width: disc.activeFocus ? 2 : 0
            border.color: Look.focusRing
        }
    }
    TaosText {
        id: label
        y: 42
        width: parent.width
        text: disc.theme.name
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        maximumLineCount: 3
        elide: Text.ElideRight
        font.pixelSize: Look.small
        font.weight: disc.theme.current ? Font.DemiBold : Font.Normal
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: { disc.forceActiveFocus(); disc.chose() }
    }
}
