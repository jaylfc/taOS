// SPDX-License-Identifier: AGPL-3.0-or-later
// Glass frame (style C): one glass pane around the window (top 44 px, sides and
// bottom 8 px, radius 24; 0 sides/bottom and radius 0 when maximised), 15 px ring
// buttons on the left with glyphs on group hover, icon and title centred.
import QtQuick
import org.kde.kwin.decoration

Item {
    id: frame
    required property var root
    required property var deco

    readonly property bool active: root.active
    readonly property bool maxed: root.maxed
    readonly property bool light: root.lightScheme
    readonly property int frameRadius: maxed ? 0 : 24
    readonly property int animMs: root.animationsEnabled ? 150 : 0

    readonly property color glassTop: light ? Qt.rgba(0.96, 0.97, 0.98, active ? 0.78 : 0.72) : Qt.rgba(0.11, 0.11, 0.12, active ? 0.68 : 0.62)
    readonly property color glassBottom: light ? Qt.rgba(0.92, 0.93, 0.95, active ? 0.86 : 0.80) : Qt.rgba(0.09, 0.09, 0.10, active ? 0.80 : 0.74)
    readonly property color rimTop: light ? Qt.rgba(1, 1, 1, 0.95) : Qt.rgba(1, 1, 1, 0.36)
    readonly property color rimBottom: light ? Qt.rgba(1, 1, 1, 0.44) : Qt.rgba(1, 1, 1, 0.10)
    readonly property color ink: light ? "#18181A" : "#F2F2F4"
    readonly property color inkInactive: light ? "#3A3A3E" : "#C4C4CA"
    readonly property color danger: "#E0786F"

    readonly property bool canClose: deco.client.closeable !== undefined ? deco.client.closeable : true
    readonly property bool canMin: deco.client.minimizeable !== undefined ? deco.client.minimizeable : true
    readonly property bool canMax: deco.client.maximizeable !== undefined ? deco.client.maximizeable : true

    // Blur shape = the entire glass frame pane.
    readonly property var blurRects: {
        var ox = maxed ? 0 : (-root.padding.left + 1);
        var oy = maxed ? 0 : (-root.padding.top + 1);
        return [{ x: root.px + ox, y: root.py + oy, width: root.winW, height: root.winH, radius: frameRadius }];
    }

    // Main glass pane behind/around client area (KWin's blur clips out client area automatically).
    Rectangle {
        x: root.px; y: root.py
        width: root.winW; height: root.winH
        radius: frame.frameRadius
        gradient: Gradient {
            GradientStop { position: 0.0; color: frame.glassTop }
            GradientStop { position: 1.0; color: frame.glassBottom }
        }

        RimBorder {
            anchors.fill: parent
            visible: !frame.maxed
            radius: frame.frameRadius
            rimTop: frame.rimTop
            rimBottom: frame.rimBottom
        }
    }

    // ---- buttons: 15 px rings on the left, glyphs on pointing at the group ----
    Row {
        id: btnRow
        x: root.px + (frame.maxed ? 12 : 16)
        y: root.py + Math.round((root.titleHeight - 24) / 2)
        spacing: 2
        property bool groupHovered: closeB.hovered || minB.hovered || maxB.hovered

        RingButton { id: closeB; visible: frame.canClose; buttonType: DecorationOptions.DecorationButtonClose; glyph: "close" }
        RingButton { id: minB; visible: frame.canMin; buttonType: DecorationOptions.DecorationButtonMinimize; glyph: "minimise" }
        RingButton { id: maxB; visible: frame.canMax; buttonType: DecorationOptions.DecorationButtonMaximizeRestore; glyph: frame.maxed ? "restore" : "maximise" }
    }

    // ---- icon and title in the middle ----
    Row {
        readonly property real side: btnRow.x - root.px + btnRow.width + 12
        x: root.px + side
        y: root.py
        width: Math.max(0, root.winW - 2 * side)
        height: root.titleHeight
        spacing: 8

        Item {
            width: parent.width; height: parent.height
            Row {
                anchors.centerIn: parent
                width: Math.min(parent.width, titleTxt.implicitWidth + 24)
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
                        color: Qt.rgba(frame.ink.r, frame.ink.g, frame.ink.b, 0.14)
                        Text {
                            anchors.centerIn: parent
                            text: (deco.client.caption && deco.client.caption.length > 0) ? deco.client.caption.charAt(0).toUpperCase() : "T"
                            color: frame.active ? frame.ink : frame.inkInactive
                            font.family: "Inter"; font.pixelSize: 10; font.weight: Font.Bold
                        }
                    }
                }

                Text {
                    id: titleTxt
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.max(0, parent.width - 24)
                    text: deco.client.caption
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: frame.active ? frame.ink : frame.inkInactive
                    font.family: "Inter"
                    font.pixelSize: 13
                    font.weight: Font.DemiBold
                    renderType: Text.NativeRendering
                }
            }
        }
    }

    component RingButton: DecorationButton {
        id: b
        property string glyph: "close"
        width: 24; height: 24
        readonly property real glyphAlpha: btnRow.groupHovered ? (frame.active ? 0.95 : 0.75) : 0

        Rectangle {
            anchors.centerIn: parent
            width: 15; height: 15; radius: 7.5
            color: (b.hovered && b.glyph === "close") ? (b.pressed ? Qt.darker(frame.danger, 1.2) : frame.danger)
                 : b.pressed ? Qt.rgba(frame.ink.r, frame.ink.g, frame.ink.b, 0.30)
                 : b.hovered ? Qt.rgba(frame.ink.r, frame.ink.g, frame.ink.b, 0.18)
                 : "transparent"
            border.width: (b.hovered && b.glyph === "close") ? 0 : 1.4
            border.color: Qt.rgba(frame.ink.r, frame.ink.g, frame.ink.b, frame.active ? 0.55 : 0.30)
            Behavior on color { enabled: frame.animMs > 0; ColorAnimation { duration: 90 } }

            Item {
                anchors.centerIn: parent
                width: 7; height: 7
                opacity: b.glyphAlpha
                Behavior on opacity { enabled: frame.animMs > 0; NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                readonly property color c: (b.hovered && b.glyph === "close") ? "#0B0B0C" : frame.ink
                Rectangle { visible: b.glyph === "close"; anchors.centerIn: parent; width: 8; height: 1.3; rotation: 45; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "close"; anchors.centerIn: parent; width: 8; height: 1.3; rotation: -45; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "minimise"; anchors.centerIn: parent; width: 7; height: 1.3; color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "maximise"; anchors.centerIn: parent; width: 6; height: 6; color: "transparent"; border.width: 1.2; border.color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "restore"; x: 2; y: 0; width: 5; height: 5; color: "transparent"; border.width: 1.2; border.color: parent.c; antialiasing: true }
                Rectangle { visible: b.glyph === "restore"; x: 0; y: 2; width: 5; height: 5; color: frame.glassBottom; border.width: 1.2; border.color: parent.c; antialiasing: true }
            }
        }
    }
}
