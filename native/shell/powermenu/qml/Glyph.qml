// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes

// The two signs of the menu, drawn on a 24 px square: "reboot" (a turning arrow) and "poweroff".
Shape {
    id: glyph
    property string kind
    property color ink
    width: 24
    height: 24
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
        strokeColor: glyph.ink
        strokeWidth: 2
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin
        PathSvg { path: glyph.kind === "reboot" ? "M 20 12 A 8 8 0 1 1 17.7 6.3 L 20 8.6 M 20 4 L 20 8.6 L 15.4 8.6" : "M 7 6.4 A 8 8 0 1 0 17 6.4 M 12 3 L 12 11" }
    }
}
