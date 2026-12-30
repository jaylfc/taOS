// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import Taos.Dock

// What one dock item looks like inside its icon box: an app's icon (or its fallback letter), the apps item's nine dots,
// a system or widget glyph, and the small marks (minimised, location, a count badge). The hover and focus plate and
// the cells' shape sit behind it. Behaviour lives in DockItem.
Item {
    id: face
    property Item slot
    readonly property bool cells: slot.cells
    readonly property int mark: Math.max(14, Math.round(16 * Dock.unit))   // the corner badges
    readonly property bool glyph: (slot.kind === "system" && slot.itemId !== "status") || (slot.kind === "widget" && slot.itemId !== "clock")

    // the cell: a hexagon (pointy top) or a square, the accent at 16 percent, 34 percent on hover, solid for the focused app
    Shape {
        id: hexShape
        visible: face.cells && !slot.isClock
        width: slot.cellW
        height: slot.cellH
        x: (parent.width - width) / 2
        y: (parent.height - height) / 2
        z: -1
        antialiasing: true
        preferredRendererType: Shape.CurveRenderer
        property color fill: slot.focused && !slot.isMin ? Theme.accent
            : Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, slot.hovered || slot.pressed ? 0.34 : 0.16)
        Behavior on fill { enabled: !Theme.reduceMotion; ColorAnimation { duration: 150 } }
        ShapePath {
            fillColor: hexShape.fill
            strokeColor: slot.kbd ? Theme.attention : "transparent"
            strokeWidth: slot.kbd ? 2 : 0
            joinStyle: ShapePath.MiterJoin
            PathPolyline {
                path: slot.hexCells
                    ? [Qt.point(23, 0), Qt.point(46, 13), Qt.point(46, 39), Qt.point(23, 52), Qt.point(0, 39), Qt.point(0, 13), Qt.point(23, 0)]
                    : [Qt.point(0, 0), Qt.point(46, 0), Qt.point(46, 52), Qt.point(0, 52), Qt.point(0, 0)]
            }
        }
    }
    Rectangle {   // focus and press plate (hover uses spring lift + scale instead of a box)
        visible: !face.cells && (slot.kbd || slot.pressed)
        anchors.fill: parent
        anchors.margins: -3
        radius: Math.round(10 * Theme.radiusScale)
        color: slot.pressed ? Theme.pressed : "transparent"
        border.width: slot.kbd ? 2 : 0
        border.color: Theme.focusRing
        Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 120 } }
    }
    Image {
        id: img
        anchors.fill: parent
        visible: ok
        source: (slot.kind === "app" || slot.kind === "minimised")
                ? "image://dockicon/" + (slot.icon !== "" ? slot.icon : "taos-app-fallback")
                  + "?v=" + (Theme.dark ? "dark" : "light")
                  + (Dock.iconRevision ? "&r=" + Dock.iconRevision : "")
                : ""
        sourceSize.width: Dock.iconSize * 2
        sourceSize.height: Dock.iconSize * 2
        fillMode: Image.PreserveAspectFit
        smooth: true
        asynchronous: false
        cache: true
        readonly property bool ok: status === Image.Ready && implicitWidth > 1
        // cells: the icon in greys, darker on the focused app's solid cell
        layer.enabled: face.cells
        layer.effect: MultiEffect {
            saturation: -1.0                                      // one ink, not the app's colours
            brightness: slot.focused && !slot.isMin ? -0.55 : 0.25
            contrast: 0.3
        }
    }
    // the apps item: four dots (2x2) in the accent colour, the way into every app (the launcher)
    Grid {
        objectName: "launcherDots"
        visible: slot.kind === "apps"
        anchors.centerIn: parent
        columns: 2
        readonly property int dotPx: Math.max(5, Math.round(face.width * 8 / 28))
        spacing: Math.max(2, Math.round(face.width * 4 / 28))
        Repeater {
            model: 4
            Rectangle {
                required property int index
                width: parent.dotPx; height: parent.dotPx
                radius: Math.max(2, Math.round(width * 3 / 8 * Theme.radiusScale))
                color: Theme.accent
            }
        }
    }
    ZoneGlyph {
        visible: face.glyph
        kind: slot.itemId
        anchors.centerIn: parent
        width: Math.round(parent.width * 0.78)
        height: width
        color: face.cells ? Theme.accent : Theme.text
    }
    Rectangle {   // bundled fallback glyph: an app with no icon
        visible: !img.ok && (slot.kind === "app" || slot.kind === "minimised")
        anchors.fill: parent
        anchors.margins: 3
        radius: Dock.iconSize / 4
        color: Theme.raised
        border.width: 1
        border.color: Theme.hairline
        Text {
            anchors.centerIn: parent
            text: slot.name.length > 0 ? slot.name.charAt(0).toUpperCase() : "?"
            color: Theme.textSecondary
            font.family: Theme.fontStack
            font.pixelSize: Math.max(10, Math.round(Dock.iconSize * 0.42))
            font.weight: Font.DemiBold
        }
    }
    Rectangle {   // minimised badge: a small bar, bottom corner
        visible: slot.isMin
        width: face.mark; height: face.mark; radius: face.mark / 2
        x: parent.width - face.mark * 0.75; y: parent.height - face.mark * 0.75
        color: Theme.raised
        border.width: 1
        border.color: Theme.hairline
        Rectangle { anchors.centerIn: parent; width: face.mark / 2; height: 2; radius: 1; color: Theme.text }
    }
    Rectangle {   // minimised mark: a small badge with a bar, when the app has a minimised window
        visible: slot.kind === "app" && slot.minimisedCount > 0 && DockSettings.minimiseIntoIcon
        width: face.mark; height: face.mark; radius: face.mark / 2
        x: -face.mark * 0.25
        y: -face.mark * 0.25
        color: Theme.raised
        border.width: 1
        border.color: Theme.hairline
        Rectangle { anchors.centerIn: parent; width: face.mark / 2; height: 2; radius: 1; color: Theme.text }
    }
    Rectangle {   // location corner mark: a small letter badge, bottom corner, when the app runs somewhere
        visible: slot.showLocation
        width: face.mark; height: face.mark; radius: face.mark / 2
        x: parent.width - face.mark * 0.75; y: parent.height - face.mark * 0.75
        color: slot.locationLetter === "H" ? Theme.accentDim : Theme.accent
        border.width: 1
        border.color: Theme.ground
        Text {
            anchors.centerIn: parent
            text: slot.locationLetter
            color: slot.locationLetter === "H" ? Theme.text : Theme.accentText
            font.family: Theme.fontStack
            font.pixelSize: Math.max(10, Math.round(10 * Dock.unit))
            font.weight: Font.DemiBold
        }
    }
    Rectangle {   // count badge: top corner, Notifications and Decisions (Downloads says its count in the tooltip), for a known count above zero
        objectName: "countBadge"
        visible: (slot.itemId === "notifications" || slot.itemId === "decisions") && slot.badge > 0
        height: face.mark
        width: Math.max(face.mark, badgeText.implicitWidth + 8)
        radius: face.mark / 2
        x: parent.width - width / 2 - 2
        y: -Math.round(4 * Dock.unit)
        color: Theme.accent
        border.width: 1
        border.color: Theme.ground
        Text {
            id: badgeText
            anchors.centerIn: parent
            text: slot.badge > 99 ? "99+" : String(slot.badge)
            color: Theme.accentText
            font.family: Theme.fontDataStack
            font.pixelSize: Math.max(10, Math.round(10 * Dock.unit))
            font.weight: Font.DemiBold
        }
    }
}
