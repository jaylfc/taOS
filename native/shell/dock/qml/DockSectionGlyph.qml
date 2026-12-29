// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Dock

// One line glyph per section, on a 24 unit grid at the theme's text colour (paths drawn here: no artwork, no licence).
Item {
    id: g
    property string section
    property color color: Theme.text
    readonly property var paths: ({
        agents: "M7 8h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM12 8V4.5M9.5 13v1M14.5 13v1",
        cpu: "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4",
        memory: "M4 7h16v9H4zM8 16v3M12 16v3M16 16v3M8 10v3M12 10v3M16 10v3",
        limits: "M4 16a8 8 0 1 1 16 0M12 16l4-5",
        disk: "M4 13h16v6H4zM4 13l3-8h10l3 8M16 16h.01",
        status: "M4 9v6h4l5 4V5L8 9zM16.5 8.5a5 5 0 0 1 0 7",
        pill: "M9 18a2.5 2.5 0 1 1-2.500-2.500A2.500 2.500 0 0 1 9 18V6l10-2v12a2.5 2.5 0 1 1-2.500-2.500A2.500 2.500 0 0 1 19 16",
        search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5",
        overview: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
        notifications: "M6 16V11a6 6 0 0 1 12 0v5l1.500 2h-15zM10 21h4",
        downloads: "M12 3.500v10M8 9.500l4 4 4-4M4 14v6h16v-6",
        clock: "M12 5a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 9v4l2.500 2M10 2h4"
    })
    width: 18; height: 18
    Shape {
        width: 24; height: 24
        scale: g.width / 24
        transformOrigin: Item.TopLeft
        antialiasing: true
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: g.color
            strokeWidth: 1.7
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: g.paths[g.section] || "" }
        }
    }
}
