// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Style 1.0

// The "new taOS" choice-card mark (msg 10125 item 1): a machine (rounded
// screen plate on a stand) with a small plus badge, drawn as strokes so it
// stays crisp at any size and follows the theme.
Item {
    id: icon
    property int size: 30
    property color color: TaosStyle.text
    property color accentColor: TaosStyle.accent

    implicitWidth: icon.size
    implicitHeight: icon.size
    width: implicitWidth
    height: implicitHeight

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        // Screen plate.
        ShapePath {
            fillColor: "transparent"
            strokeColor: icon.color
            strokeWidth: 2
            startX: 5; startY: 7
            PathLine { x: 19; y: 7 }
            PathQuad { x: 21; y: 7; controlX: 21; controlY: 7 }
            PathLine { x: 21; y: 16 }
            PathQuad { x: 21; y: 18; controlX: 21; controlY: 18 }
            PathLine { x: 5; y: 18 }
            PathQuad { x: 3; y: 18; controlX: 3; controlY: 18 }
            PathLine { x: 3; y: 9 }
            PathQuad { x: 3; y: 7; controlX: 3; controlY: 7 }
            PathLine { x: 5; y: 7 }
        }
        // Stand.
        ShapePath {
            fillColor: "transparent"
            strokeColor: icon.color
            strokeWidth: 2
            startX: 12; startY: 18
            PathLine { x: 12; y: 21 }
            PathMove { x: 8; y: 23 }
            PathLine { x: 16; y: 23 }
        }
    }
    // Plus badge, top right: the machine is NEW.
    Rectangle {
        x: icon.width - 11; y: 0
        width: 12; height: 12; radius: 6
        color: icon.accentColor
        Rectangle {
            anchors.centerIn: parent
            width: 6; height: 2; radius: 1
            color: TaosStyle.accentText
        }
        Rectangle {
            anchors.centerIn: parent
            width: 2; height: 6; radius: 1
            color: TaosStyle.accentText
        }
    }
}
