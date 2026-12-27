// SPDX-License-Identifier: AGPL-3.0-or-later
// Islands (style B, default): two floating glass islands above the window.
// Island 1 (left): close, minimise, full size (glyphs always visible, 32x28 cells).
// Island 2 (next to it): app icon and title, elided, never wider than remaining space.
// Strip between and beside the islands is transparent and still drags the window;
// top 3 px resize. Blur shape covers only the two islands.
import QtQuick
import org.kde.kwin.decoration

Item {
    id: islands
    required property var root
    required property var deco

    readonly property bool active: root.active
    readonly property bool maxed: root.maxed
    readonly property bool light: root.lightScheme
    readonly property bool hideNow: root.hideInactive && !active && !stripHover.hovered
    readonly property int islandH: 40
    readonly property int islandR: 20
    readonly property int islandGap: 8
    readonly property int sideInset: maxed ? 4 : 0
    readonly property int topY: root.py + (maxed ? 4 : 0)
    readonly property int animMs: root.animationsEnabled ? 160 : 0

    // Colours from the taOS glass mockup (dark & light, >= 4.5:1 title contrast on white or black behind).
    readonly property color glassTop: light ? Qt.rgba(0.96, 0.97, 0.98, 0.78) : Qt.rgba(0.11, 0.11, 0.12, 0.68)
    readonly property color glassBottom: light ? Qt.rgba(0.92, 0.93, 0.95, 0.86) : Qt.rgba(0.09, 0.09, 0.10, 0.80)
    readonly property color rimTop: light ? Qt.rgba(1, 1, 1, 0.95) : Qt.rgba(1, 1, 1, 0.36)
    readonly property color rimBottom: light ? Qt.rgba(1, 1, 1, 0.44) : Qt.rgba(1, 1, 1, 0.10)
    readonly property color ink: light ? "#18181A" : "#F2F2F4"
    readonly property color inkInactive: light ? "#3A3A3E" : "#C4C4CA"
    readonly property color danger: "#E0786F"

    readonly property bool canClose: deco.client.closeable !== undefined ? deco.client.closeable : true
    readonly property bool canMin: deco.client.minimizeable !== undefined ? deco.client.minimizeable : true
    readonly property bool canMax: deco.client.maximizeable !== undefined ? deco.client.maximizeable : true
    readonly property int visibleButtons: (canClose ? 1 : 0) + (canMin ? 1 : 0) + (canMax ? 1 : 0)

    readonly property real island1X: root.px + sideInset
    readonly property real island1W: Math.max(0, visibleButtons > 0 ? visibleButtons * 32 + 12 : 0)
    readonly property real island2X: island1W > 0 ? island1X + island1W + islandGap : island1X
    readonly property real maxIsland2W: Math.max(0, root.px + root.winW - sideInset - island2X)
    // 12 + 14 margins, 16 icon, 8 between them, and 2 so that rounding never cuts a title that fits.
    readonly property real naturalIsland2W: Math.ceil(titleMetrics.advanceWidth) + 52
    readonly property real island2W: Math.min(maxIsland2W, Math.max(88, naturalIsland2W))

    // Blur rectangles in item coordinates: KWin's Aurorae moves the mask by the padding itself (updateBlur),
    // and adds 1 px both ways, which is taken off here so that the blur lies exactly under the glass.
    readonly property var blurRects: {
        if (hideNow) return [];
        var list = [];
        var o = maxed ? 0 : -1;
        if (island1W > 0) {
            list.push({ x: island1X + o, y: topY + o, width: island1W, height: islandH, radius: islandR });
        }
        if (island2W > 0) {
            list.push({ x: island2X + o, y: topY + o, width: island2W, height: islandH, radius: islandR });
        }
        return list;
    }

    TextMetrics {
        id: titleMetrics
        font.family: "Inter"
        font.pixelSize: 13
        font.weight: Font.DemiBold
        text: deco.client.caption || ""
    }

    // Hovering anywhere on the reserved 48 px strip brings hidden islands back immediately.
    Item {
        x: root.px; y: root.py
        width: root.winW; height: root.titleHeight
        HoverHandler { id: stripHover }
    }

    Item {
        id: islandLayer
        anchors.fill: parent
        opacity: islands.hideNow ? 0 : 1
        Behavior on opacity {
            enabled: islands.animMs > 0
            NumberAnimation { duration: islands.animMs; easing.type: Easing.OutCubic }
        }

        // ---- Island 1: window control buttons ----
        Rectangle {
            id: btnIsland
            visible: islands.island1W > 0
            x: islands.island1X; y: islands.topY
            width: islands.island1W; height: islands.islandH
            radius: islands.islandR
            gradient: Gradient {
                GradientStop { position: 0.0; color: islands.glassTop }
                GradientStop { position: 1.0; color: islands.glassBottom }
            }

            RimBorder {
                anchors.fill: parent
                radius: islands.islandR
                rimTop: islands.rimTop
                rimBottom: islands.rimBottom
            }

            Row {
                anchors.centerIn: parent
                spacing: 0
                IslandButton {
                    visible: islands.canClose
                    buttonType: DecorationOptions.DecorationButtonClose
                    glyph: "close"
                }
                IslandButton {
                    visible: islands.canMin
                    buttonType: DecorationOptions.DecorationButtonMinimize
                    glyph: "minimise"
                }
                IslandButton {
                    visible: islands.canMax
                    buttonType: DecorationOptions.DecorationButtonMaximizeRestore
                    glyph: islands.maxed ? "restore" : "maximise"
                }
            }
        }

        // ---- Island 2: app icon and title ----
        Rectangle {
            id: titleIsland
            visible: islands.island2W > 0
            x: islands.island2X; y: islands.topY
            width: islands.island2W; height: islands.islandH
            radius: islands.islandR
            gradient: Gradient {
                GradientStop { position: 0.0; color: islands.glassTop }
                GradientStop { position: 1.0; color: islands.glassBottom }
            }

            RimBorder {
                anchors.fill: parent
                radius: islands.islandR
                rimTop: islands.rimTop
                rimBottom: islands.rimBottom
            }

            Row {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 14
                spacing: 8

                Item {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 16; height: 16

                    Loader {
                        id: appIconLoader
                        anchors.fill: parent
                        source: "AppIcon.qml"
                        onLoaded: {
                            if (item) {
                                item.iconSource = Qt.binding(function() { return deco.client.icon; });
                            }
                        }
                    }

                    Rectangle {
                        anchors.fill: parent
                        radius: 4
                        visible: !(appIconLoader.item && appIconLoader.item.hasIcon)
                        color: Qt.rgba(islands.ink.r, islands.ink.g, islands.ink.b, 0.14)
                        Text {
                            anchors.centerIn: parent
                            text: (deco.client.caption && deco.client.caption.length > 0) ? deco.client.caption.charAt(0).toUpperCase() : "T"
                            color: islands.active ? islands.ink : islands.inkInactive
                            font.family: "Inter"; font.pixelSize: 10; font.weight: Font.Bold
                        }
                    }
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.max(0, parent.width - 24)
                    text: deco.client.caption
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: islands.active ? islands.ink : islands.inkInactive
                    font.family: "Inter"
                    font.pixelSize: 13
                    font.weight: Font.DemiBold
                    renderType: Text.NativeRendering
                }
            }
        }
    }

    component IslandButton: DecorationButton {
        id: b
        property string glyph: "close"
        width: 32; height: 28

        Rectangle {
            anchors.centerIn: parent
            width: 28; height: 24; radius: 12
            color: !b.enabled ? "transparent"
                 : (b.hovered && b.glyph === "close") ? (b.pressed ? Qt.darker(islands.danger, 1.2) : islands.danger)
                 : b.pressed ? Qt.rgba(islands.ink.r, islands.ink.g, islands.ink.b, 0.22)
                 : b.hovered ? Qt.rgba(islands.ink.r, islands.ink.g, islands.ink.b, 0.12)
                 : "transparent"
            Behavior on color { enabled: islands.animMs > 0; ColorAnimation { duration: 90 } }

            Item {
                anchors.centerIn: parent
                width: 9; height: 9
                readonly property color c: (b.hovered && b.glyph === "close") ? "#0B0B0C" : (islands.active ? islands.ink : islands.inkInactive)
                Rectangle { visible: b.glyph === "close"; anchors.centerIn: parent; width: 10; height: 1.4; rotation: 45; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "close"; anchors.centerIn: parent; width: 10; height: 1.4; rotation: -45; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "minimise"; anchors.centerIn: parent; width: 9; height: 1.4; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "maximise"; anchors.centerIn: parent; width: 8; height: 8; radius: 1.5; color: "transparent"; border.width: 1.3; border.color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "restore"; x: 2; y: 0; width: 6; height: 6; radius: 1; color: "transparent"; border.width: 1.2; border.color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "restore"; x: 0; y: 2; width: 6; height: 6; radius: 1; color: islands.glassBottom; border.width: 1.2; border.color: parent.c; antialiasing: true }
            }
        }
    }
}
