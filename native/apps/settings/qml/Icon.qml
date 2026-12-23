// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Style 1.0

// Line icons for the sidebar, drawn from 24 x 24 paths in the theme's text colour.
Item {
    id: icon
    property string name: ""
    property color color: TaosStyle.textSecondary
    property real size: 18
    width: size; height: size
    readonly property var paths: ({
        appearance: "M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18z M12 3v18 M12 3a9 9 0 0 1 0 18z",
        display: "M3 5h18v11H3z M8 20h8 M12 16v4",
        lock: "M6 11h12v9H6z M8.5 11V8a3.5 3.5 0 0 1 7 0v3 M12 15v2",
        dock: "M3 6h18v12H3z M6 15h12",
        notifications: "M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15z M10 20.5a2 2 0 0 0 4 0",
        desktop: "M4 5h10v8H4z M10 11h10v8H10z",
        sound: "M4 9v6h4l5 4V5L8 9z M16.5 9a4 4 0 0 1 0 6 M19 6.5a8 8 0 0 1 0 11",
        network: "M2.5 9a14 14 0 0 1 19 0 M5.5 12.5a10 10 0 0 1 13 0 M8.5 16a5.5 5.5 0 0 1 7 0 M12 19.5h.01",
        controller: "M4 4h16v7H4z M4 13h16v7H4z M7 7.5h.01 M7 16.5h.01 M16 7.5h2 M16 16.5h2",
        apps: "M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z",
        about: "M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18z M12 11v6 M12 7.5h.01",
        gpu: "M2 7h18v10H2z M20 10h2 M20 14h2 M9 9.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5z M14 10.5h3 M14 13.5h3 M5 17v3",
        updates: "M20 12a8 8 0 1 1-2.5-5.8 M20 4v5h-5",
        check: "M5 12.5l4.5 4.5L19 7.5",
        search: "M11 4a7 7 0 1 0 0 14a7 7 0 0 0 0-14z M16 16l5 5",
        back: "M15 5l-7 7l7 7",
        check: "M5 12.5l4.5 4.5L19 7.5",
        play: "M8 5.5v13l10.5-6.5z",
        remove: "M6 6l12 12 M18 6L6 18"
    })
    Shape {
        anchors.centerIn: parent
        width: 24; height: 24
        scale: icon.size / 24
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: icon.color
            strokeWidth: 1.7
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: icon.paths[icon.name] || "" }
        }
    }
    Accessible.ignored: true
}
