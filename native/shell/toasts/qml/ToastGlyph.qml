// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes

// The line icons of a toast's round buttons (24 unit grid, round caps). Decorative: the button carries the name.
Shape {
    id: g
    property string name: ""
    property color color
    property real size: 20
    readonly property var paths: ({
        "x": "M7 7 17 17 M17 7 7 17",
        "check": "M5 12.5 10 17.5 19.5 7",
        "send": "M12 19 12 5 M6 11 12 5 18 11",
        "minus": "M5 12 19 12"
    })
    width: size
    height: size
    preferredRendererType: Shape.CurveRenderer
    Accessible.ignored: true
    ShapePath {
        strokeColor: g.color
        strokeWidth: 2.2
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin
        scale: Qt.size(g.size / 24, g.size / 24)
        PathSvg { path: g.paths[g.name] || "" }
    }
}
