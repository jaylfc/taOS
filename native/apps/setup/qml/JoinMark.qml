// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Style 1.0

// The "join" choice-card mark (msg 10125 item 1): two machines linked by a
// line, drawn as strokes so it stays crisp and follows the theme.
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
        // Left machine (this one).
        ShapePath {
            fillColor: "transparent"
            strokeColor: icon.color
            strokeWidth: 2
            startX: 3; startY: 12
            PathLine { x: 10; y: 12 }
            PathLine { x: 10; y: 20 }
            PathLine { x: 3; y: 20 }
            PathLine { x: 3; y: 12 }
        }
        // Right machine (the controller).
        ShapePath {
            fillColor: "transparent"
            strokeColor: icon.color
            strokeWidth: 2
            startX: 18; startY: 6
            PathLine { x: 25; y: 6 }
            PathLine { x: 25; y: 14 }
            PathLine { x: 18; y: 14 }
            PathLine { x: 18; y: 6 }
        }
        // The link between them.
        ShapePath {
            fillColor: "transparent"
            strokeColor: icon.accentColor
            strokeWidth: 2
            startX: 10; startY: 16
            PathLine { x: 18; y: 10 }
        }
    }
}
