// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Apps 1.0

Item {
    id: root
    property string name: "cloudy"
    property color color: Look.textSecondary
    property real size: 24
    property real stroke: 1.8
    implicitWidth: size
    implicitHeight: size
    Accessible.ignored: true

    readonly property var paths: ({
        "clear-day": "M12 2v2 M12 20v2 M4.93 4.93l1.41 1.41 M17.66 17.66l1.41 1.41 M2 12h2 M20 12h2 M4.93 19.07l1.41-1.41 M17.66 6.34l1.41-1.41 M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10z",
        "clear-night": "M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z",
        "partly-cloudy-day": "M12 2v1 M4.93 4.93l.7.7 M2 12h1 M20 12h2 M17.66 6.34l.7-.7 M13 8a4 4 0 0 0-7.5 2A3.5 3.5 0 0 0 6 17h11a3 3 0 0 0 .5-5.97A4 4 0 0 0 13 8z",
        "partly-cloudy-night": "M16 3a5 5 0 0 0 5 7 5 5 0 0 1-5-7z M6 17h11a3 3 0 0 0 .5-5.97A4 4 0 0 0 10 9a4 4 0 0 0-7.5 2A3.5 3.5 0 0 0 6 17z",
        "cloudy": "M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z",
        "fog": "M4 14h16 M4 18h16 M4 10h16 M6 6h12",
        "drizzle": "M8 19v2 M8 13v2 M16 19v2 M16 13v2 M12 21v2 M12 15v2 M20 16.58A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25",
        "rain": "M16 13v8 M8 13v8 M12 15v8 M20 16.58A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25",
        "snow": "M20 17.58A5 5 0 0 0 18 8h-1.26A8 8 0 1 0 4 16.25 M8 16h.01 M8 20h.01 M12 18h.01 M12 22h.01 M16 16h.01 M16 20h.01",
        "thunder": "M19 16.9A5 5 0 0 0 18 7h-1.26a8 8 0 1 0-11.62 9 M13 11l-4 6h6l-4 6"
    })

    function lookup(n) {
        const d = paths[n]
        return d || paths["cloudy"]
    }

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
            PathSvg { path: root.lookup(root.name) }
        }
    }
}
