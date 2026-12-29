// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Dock

// One 24 px stroke (or filled) glyph of the pill, drawn at any size.
Item {
    id: pg
    property string svgPath: ""
    property color color: Theme.text
    property bool filled: false
    width: 18
    height: 18
    Shape {
        width: 24; height: 24
        scale: pg.width / 24.0
        transformOrigin: Item.TopLeft
        antialiasing: true
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: pg.color
            strokeWidth: 1.6
            fillColor: pg.filled ? pg.color : "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: pg.svgPath }
        }
    }
}
