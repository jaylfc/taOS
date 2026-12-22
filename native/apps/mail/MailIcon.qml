// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Apps 1.0

// The few line icons Mail needs that the shared Glyph does not have (24 unit grid).
Item {
    id: root
    property string name: "mail"
    property color color: Look.textSecondary
    property real size: 16
    property real stroke: 1.8
    implicitWidth: size
    implicitHeight: size
    Accessible.ignored: true
    readonly property var paths: ({
        "mail": "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M22 6l-10 7L2 6",
        "mail-open": "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M22 6l-10 7L2 6 M4 18V8l8 5 8-5v10",
        "paper-plane": "M21 3l-7 18-4-7-7-4z",
        "reply": "M9 18 3 12 9 6 M21 6a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v12a4 4 0 0 0 4 4h8",
        "forward": "M15 18 21 12 15 6 M3 6a4 4 0 0 1 4-4h8a4 4 0 0 1 4 4v12a4 4 0 0 1-4 4H7",
        "flag": "M12 3v18 M5 6h14 M5 12h14",
        "archive": "M21 21H3 M3 8V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v3 M10 12v8 M14 12v8",
        "trash": "M3 6h18 M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6 M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2",
        "draft": "M16 3h5v5 M8 21v-5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v5 M8 10h8",
        "spam": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z M12 6v6l4 2",
        "folder": "M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-.82-1.2A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z",
        "send": "M21 3l-7 18-4-7-7-4z",
        "edit": "M17 3a2.85 2.85 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5z",
        "warning": "M10.3 2.18a2 2 0 0 0-1.8 0L2 18a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2L14 2.18a2 2 0 0 0-1.8 0z M12 9v4 M12 17h.01",
    })
    Shape {
        x: Math.round((root.width - root.size) / 2)
        y: Math.round((root.height - root.size) / 2)
        width: 24; height: 24
        scale: root.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.stroke
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.paths[root.name] || "" }
        }
    }
}
