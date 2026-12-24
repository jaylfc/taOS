// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS window title bar for KWin (an Aurorae QML theme). Built on KWin's Aurorae decoration API
// (org.kde.kwin.decoration, GPL-2.0-or-later, KDE); the drawing here is our own.
// Colours and sizes follow the taOS graphite theme (native/shell/common/resources/themes/graphite,
// dark variant) and the taos-frame window buttons (round shape: monochrome discs, close turns to the
// danger colour on hover).
import QtQuick
import org.kde.kwin.decoration

Decoration {
    id: root
    // ---- tokens (graphite, dark) ------------------------------------------------------------------
    readonly property color barActive: "#1A1A1C"      // raised
    readonly property color barInactive: "#131314"    // surface
    readonly property color hairline: Qt.rgba(1, 1, 1, 0.08)
    readonly property color ink: "#EDEDEE"            // text
    readonly property color inkInactive: "#8F8F94"    // textTertiary
    readonly property color danger: "#E0786F"
    readonly property int titleHeight: 34
    readonly property int radius: 10
    readonly property int buttonSize: 12
    readonly property int buttonCell: 20
    readonly property int buttonGap: 0     // 12 px discs, 20 px apart (the macOS rhythm)
    readonly property int edgeGap: 8
    readonly property int shadowSize: 26
    readonly property int shadowOffset: 8
    readonly property int resizeStrip: 3   // the top rows of the bar that resize; every row below them moves

    readonly property bool maxed: decoration.client.maximized
    readonly property bool active: decoration.client.active
    readonly property real px: maxed ? 0 : padding.left
    readonly property real py: maxed ? 0 : padding.top
    readonly property real winW: width - (maxed ? 0 : padding.left + padding.right)
    readonly property real winH: height - (maxed ? 0 : padding.top + padding.bottom)

    alpha: true
    Component.onCompleted: {
        borders.left = 1; borders.right = 1; borders.bottom = 1; borders.top = titleHeight;
        maximizedBorders.left = 0; maximizedBorders.right = 0; maximizedBorders.bottom = 0; maximizedBorders.top = titleHeight;
        // invisible grab area outside the window for resizing from the sides, the bottom and the corners. Aurorae
        // passes no top one on to KWin, so the top edge is grabbed inside, on the bar's first rows (titleRect).
        extendedBorders.left = 7; extendedBorders.right = 7; extendedBorders.bottom = 7;
        padding.left = shadowSize; padding.right = shadowSize;
        padding.top = shadowSize - shadowOffset; padding.bottom = shadowSize + shadowOffset;
    }
    DecorationOptions { id: options; deco: decoration }

    // ---- shadow: rings fading out from the window edge (no client area fill) ------------------------
    Repeater {
        model: root.maxed ? 0 : root.shadowSize
        Rectangle {
            readonly property int i: index + 1
            readonly property real k: 1 - index / root.shadowSize
            x: root.px - i; y: root.py - i + root.shadowOffset * k * 0.5
            width: root.winW + 2 * i; height: root.winH + 2 * i
            color: "transparent"
            border.width: 1
            border.color: Qt.rgba(0, 0, 0, (root.active ? 0.055 : 0.03) * k * k)
            topLeftRadius: root.radius + i; topRightRadius: root.radius + i
            bottomLeftRadius: i; bottomRightRadius: i
        }
    }

    // ---- window body outline and title bar ------------------------------------------------------------
    Rectangle {   // 1 px hairline around the whole window; the client covers the inside
        x: root.px; y: root.py; width: root.winW; height: root.winH
        visible: !root.maxed
        color: "transparent"
        border.width: 1
        border.color: root.hairline
        topLeftRadius: root.radius; topRightRadius: root.radius
    }
    Rectangle {
        id: bar
        x: root.px + (root.maxed ? 0 : 1); y: root.py + (root.maxed ? 0 : 1)
        width: root.winW - (root.maxed ? 0 : 2); height: root.titleHeight - (root.maxed ? 0 : 1)
        color: root.active ? root.barActive : root.barInactive
        topLeftRadius: root.maxed ? 0 : root.radius - 1; topRightRadius: root.maxed ? 0 : root.radius - 1
        Behavior on color { ColorAnimation { duration: 150 } }
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: root.hairline }
    }

    // KWin's title area (drag to move, double-click to maximise, right-click for the window menu). KWin reads its
    // rectangle in the window's own coordinates, which do not include the shadow's padding around this scene: with
    // the padding added the title area began 18 px down, and a drag on the upper half of the bar resized instead.
    Item {
        id: titleRect
        x: 0; y: root.maxed ? 0 : root.resizeStrip
        width: root.winW; height: root.titleHeight - y
        Component.onCompleted: decoration.installTitleItem(titleRect)
    }

    // ---- window buttons: close, minimise, maximise (left) ------------------------------------------
    Row {
        id: buttons
        x: root.px + root.edgeGap; y: root.py + Math.round((root.titleHeight - root.buttonCell) / 2)
        spacing: root.buttonGap
        property bool groupHovered: closeB.hovered || minB.hovered || maxB.hovered
        TaosButton { id: closeB; buttonType: DecorationOptions.DecorationButtonClose; glyph: "close" }
        TaosButton { id: minB; buttonType: DecorationOptions.DecorationButtonMinimize; glyph: "minimise" }
        TaosButton { id: maxB; buttonType: DecorationOptions.DecorationButtonMaximizeRestore; glyph: root.maxed ? "restore" : "maximise" }
    }

    Text {
        id: caption
        text: decoration.client.caption
        textFormat: Text.PlainText
        // centred on the window, never running under the buttons
        readonly property real side: buttons.x - root.px + buttons.width + 12
        x: root.px + side; width: Math.max(0, root.winW - 2 * side)
        y: root.py; height: root.titleHeight
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        color: root.active ? root.ink : root.inkInactive
        // the taOS title type: Inter 13 px semibold. KWin's title font setting (kdeglobals [WM]) reached
        // the decoration as a plain regular face, so the type is set here like the colours above.
        font.family: "Inter"
        font.pixelSize: 13
        font.weight: Font.DemiBold
        renderType: Text.NativeRendering
        Behavior on color { ColorAnimation { duration: 150 } }
    }

    component TaosButton: DecorationButton {
        id: b
        property string glyph: "close"
        width: root.buttonCell; height: root.buttonCell
        // glyphs show only while the pointer is over the button group (as on macOS); the discs alone otherwise
        readonly property real inkA: buttons.groupHovered ? (root.active ? 0.9 : 0.7) : 0
        Rectangle {
            anchors.centerIn: parent
            width: root.buttonSize; height: root.buttonSize; radius: width / 2
            color: !b.enabled ? Qt.rgba(0.93, 0.93, 0.93, 0.08)
                 : (b.hovered && b.glyph === "close") ? (b.pressed ? Qt.darker(root.danger, 1.2) : root.danger)
                 : b.pressed ? Qt.rgba(0.93, 0.93, 0.93, 0.60)
                 : b.hovered ? Qt.rgba(0.93, 0.93, 0.93, 0.46)
                 : buttons.groupHovered ? Qt.rgba(0.93, 0.93, 0.93, 0.34)
                 : Qt.rgba(0.93, 0.93, 0.93, root.active ? 0.26 : 0.12)
            Behavior on color { ColorAnimation { duration: 90 } }
            Item {
                anchors.centerIn: parent
                width: 7; height: 7
                visible: b.enabled
                opacity: b.inkA
                Behavior on opacity { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                readonly property color c: (b.hovered && b.glyph === "close") ? "#0B0B0C" : root.ink
                Rectangle { visible: b.glyph === "close"; anchors.centerIn: parent; width: 8; height: 1.3; rotation: 45; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "close"; anchors.centerIn: parent; width: 8; height: 1.3; rotation: -45; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "minimise"; anchors.centerIn: parent; width: 7; height: 1.3; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "maximise"; anchors.centerIn: parent; width: 6; height: 6; color: "transparent"; border.width: 1.2; border.color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "restore"; x: 2; y: 0; width: 5; height: 5; color: "transparent"; border.width: 1.2; border.color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "restore"; x: 0; y: 2; width: 5; height: 5; color: root.active ? root.barActive : root.barInactive; border.width: 1.2; border.color: parent.c; antialiasing: true }
            }
        }
    }
}
