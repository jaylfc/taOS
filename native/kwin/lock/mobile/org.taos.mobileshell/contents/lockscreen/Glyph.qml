// SPDX-License-Identifier: AGPL-3.0-or-later
// One icon of icons.js: up to four stroked paths on a 24x24 grid, scaled to `size`. Plain QtQuick.Shapes.
import QtQuick
import QtQuick.Shapes

Item {
    id: glyph
    property var paths: []
    property color color: "white"
    property real size: 22
    property real strokeWidth: 1.7
    width: size
    height: size

    Shape {
        width: 24
        height: 24
        scale: glyph.size / 24
        transformOrigin: Item.TopLeft
        layer.enabled: true
        layer.samples: 4
        ShapePath {
            strokeColor: glyph.color; strokeWidth: glyph.strokeWidth; fillColor: "transparent"
            capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            PathSvg { path: glyph.paths.length > 0 ? glyph.paths[0] : "" }
        }
        ShapePath {
            strokeColor: glyph.color; strokeWidth: glyph.strokeWidth; fillColor: "transparent"
            capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            PathSvg { path: glyph.paths.length > 1 ? glyph.paths[1] : "" }
        }
        ShapePath {
            strokeColor: glyph.color; strokeWidth: glyph.strokeWidth; fillColor: "transparent"
            capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            PathSvg { path: glyph.paths.length > 2 ? glyph.paths[2] : "" }
        }
        ShapePath {
            strokeColor: glyph.color; strokeWidth: glyph.strokeWidth; fillColor: "transparent"
            capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            PathSvg { path: glyph.paths.length > 3 ? glyph.paths[3] : "" }
        }
    }
}
