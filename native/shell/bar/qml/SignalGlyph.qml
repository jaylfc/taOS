// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Bar

// The Wi-Fi fan: a dot and three arcs; the lit ones show the signal (0..100).
Item {
    id: g
    property int strength: 0
    property color color: Theme.text
    readonly property int lit: strength <= 0 ? 0 : Math.max(1, Math.min(4, Math.ceil(strength / 25)))
    width: 18
    height: 16

    Rectangle { x: 7.75; y: 12; width: 2.5; height: 2.5; radius: 1.25; color: g.color; opacity: g.lit >= 1 ? 1 : 0.28 }
    Repeater {
        model: 3
        Shape {
            id: arc
            required property int index
            readonly property real r: 4.5 + index * 3.5
            anchors.fill: parent
            opacity: g.lit >= index + 2 ? 1 : 0.28
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: g.color; strokeWidth: 1.6; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                PathAngleArc { centerX: 9; centerY: 13.5; radiusX: arc.r; radiusY: arc.r; startAngle: -133; sweepAngle: 86 }
            }
        }
    }
}
