// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.QuickSettings

// The line icons of the panel, on a 24 unit grid (our own drawings, from the approved picture).
Item {
    id: g
    property string name: ""
    property color color: Theme.text
    property int size: 18
    width: size
    height: size

    readonly property var paths: ({
        wifi: "M2 9a15 15 0 0 1 20 0M5.5 12.8a10 10 0 0 1 13 0M9 16.4a5 5 0 0 1 6 0M12 20h.01",
        eth: "M4 4h16v11h-4v4H8v-4H4zM8 4v4M12 4v4M16 4v4",
        bt: "M7 7l10 10-5 4V3l5 4L7 17",
        snd: "M4 9v6h4l5 4V5L8 9zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12",
        mute: "M4 9v6h4l5 4V5L8 9zM16.5 9.5l5 5M21.5 9.5l-5 5",
        sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M19 5l-1.5 1.5M6.5 17.5 5 19",
        bell: "M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 21h4",
        moon: "M20 14A8.5 8.5 0 0 1 10 4a8.5 8.5 0 1 0 10 10z",
        shot: "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M9 9h6v6H9z",
        mon: "M3 5h18v11H3zM9 20h6M12 16v4",
        cog: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 2v4M12 18v4M2 12h4M18 12h4M5 5l2.8 2.8M16.2 16.2 19 19M19 5l-2.8 2.8M7.8 16.2 5 19",
        lock: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3",
        pow: "M12 3v9M6.5 7a8 8 0 1 0 11 0",
        car: "M9 6l6 6-6 6",
        back: "M14.5 5 8 12l6.5 7",
        rotate: "M4 8a8 8 0 0 1 14.5-3M20 4v4h-4M20 16a8 8 0 0 1-14.5 3M4 20v-4h4",
        night: "M3 18h18M7 18a5 5 0 0 1 10 0M12 6v3M5.6 9.6l2 2M18.4 9.6l-2 2"
    })

    Shape {
        width: 24; height: 24
        scale: g.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            fillColor: "transparent"
            strokeColor: g.color
            strokeWidth: Theme.iconStroke
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: g.paths[g.name] || "" }
        }
    }
}
