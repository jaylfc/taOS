// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Dock

// The line glyphs of the dock's own items, drawn here (no artwork, no licence) in the theme's text colour at the
// theme's stroke weight, on a 24 unit grid: search (a lens), overview (four tiles), notifications (a bell),
// downloads (a tray with an arrow into it). The apps item keeps its nine dots (ItemFace).
Item {
    id: g
    property string kind: "search"
    property color color: Theme.text
    readonly property real u: width / 24
    readonly property real stroke: Math.max(1.5, Theme.iconStroke * width / 16)
    Shape {
        anchors.fill: parent
        antialiasing: true
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: g.color
            strokeWidth: g.stroke
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg {
                path: {
                    var u = g.u
                    function p(x, y) { return (x * u) + " " + (y * u) }
                    if (g.kind === "search")       // lens r 6.5 at (10.5, 10.5), handle to (20, 20)
                        return "M " + p(17, 10.5) + " A " + (6.5 * u) + " " + (6.5 * u) + " 0 1 1 " + p(4, 10.5)
                             + " A " + (6.5 * u) + " " + (6.5 * u) + " 0 1 1 " + p(17, 10.5) + " M " + p(15.2, 15.2) + " L " + p(20, 20)
                    if (g.kind === "notifications") // bell body, rim, clapper
                        return "M " + p(6, 16.5) + " L " + p(6, 10.5) + " C " + p(6, 6.9) + " " + p(8.7, 4) + " " + p(12, 4)
                             + " C " + p(15.3, 4) + " " + p(18, 6.9) + " " + p(18, 10.5) + " L " + p(18, 16.5)
                             + " M " + p(4.5, 16.5) + " L " + p(19.5, 16.5) + " M " + p(10, 19.5) + " L " + p(14, 19.5)
                    if (g.kind === "downloads")     // arrow down into an open tray
                        return "M " + p(12, 3.5) + " L " + p(12, 13.5) + " M " + p(8, 9.5) + " L " + p(12, 13.5) + " L " + p(16, 9.5)
                             + " M " + p(4, 14) + " L " + p(4, 19) + " Q " + p(4, 20) + " " + p(5, 20) + " L " + p(19, 20)
                             + " Q " + p(20, 20) + " " + p(20, 19) + " L " + p(20, 14)
                    return ""
                }
            }
        }
    }
    // overview: four rounded tiles
    Repeater {
        model: g.kind === "overview" ? 4 : 0
        Rectangle {
            required property int index
            x: (index % 2 === 0 ? 4 : 13) * g.u
            y: (index < 2 ? 4 : 13) * g.u
            width: 7 * g.u
            height: 7 * g.u
            radius: 1.8 * g.u * Theme.radiusScale
            color: "transparent"
            border.width: g.stroke
            border.color: g.color
        }
    }
}
