// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS window title bar for KWin (Aurorae QML theme).
// Supports two styles selected via auroraerc:
//   - "islands" (B, default): floating glass button + title islands (48 px top, 0 sides/bottom)
//   - "glass"   (C): one glass pane around the window (44 px top, 8 px sides/bottom, radius 24)
// Real blur behind the glass is passed to KWin via supportsMask + decorationMask using the
// optional org.taos.kwin.glassregion C++ QML module loaded through a Loader.
import QtQuick
import org.kde.kwin.decoration

Decoration {
    id: root

    // ---- configuration (live-updated on KWin reconfigure) ----
    property string frameStyle: "islands"
    property bool hideInactive: false
    property bool lightScheme: false
    property bool animationsEnabled: true

    readonly property bool isGlassFrame: frameStyle === "glass"
    readonly property int titleHeight: isGlassFrame ? 44 : 48
    readonly property int resizeStrip: 3
    readonly property int shadowSize: 26
    readonly property int shadowOffset: 8

    readonly property bool maxed: decoration.client.maximized
    readonly property bool active: decoration.client.active
    readonly property int tiledSides: maxed ? 0 : (decoration.client.adjacentScreenEdges || 0)
    readonly property real px: maxed ? 0 : padding.left
    readonly property real py: maxed ? 0 : padding.top
    readonly property real winW: width - (maxed ? 0 : padding.left + padding.right)
    readonly property real winH: height - (maxed ? 0 : padding.top + padding.bottom)

    alpha: true
    property bool supportsMask: true

    // Exposed to KWin's Aurorae Decoration::updateBlur as a real QRegion (or null when plugin absent).
    property var decorationMask: blurLoader.item ? blurLoader.item.region : null
    property color accentColor: (blurLoader.item && blurLoader.item.accent && blurLoader.item.accent.a > 0)
        ? blurLoader.item.accent : Qt.rgba(0, 0, 0, 0)
    property bool accentAvailable: blurLoader.item && blurLoader.item.accent && blurLoader.item.accent.a > 0

    function parseStyle(raw) {
        var s = String(raw || "islands").toLowerCase();
        return s === "glass" ? "glass" : "islands";
    }

    function parseBool(raw, fallback) {
        if (raw === true || raw === "true" || raw === "1" || raw === 1) return true;
        if (raw === false || raw === "false" || raw === "0" || raw === 0) return false;
        return fallback;
    }

    function applyBorders() {
        if (isGlassFrame) {
            borders.left = 8; borders.right = 8; borders.bottom = 8; borders.top = 44;
            maximizedBorders.left = 0; maximizedBorders.right = 0; maximizedBorders.bottom = 0; maximizedBorders.top = 44;
        } else {
            borders.left = 0; borders.right = 0; borders.bottom = 0; borders.top = 48;
            maximizedBorders.left = 0; maximizedBorders.right = 0; maximizedBorders.bottom = 0; maximizedBorders.top = 48;
        }
        extendedBorders.left = 7; extendedBorders.right = 7; extendedBorders.bottom = 7;
        padding.left = shadowSize; padding.right = shadowSize;
        padding.top = shadowSize - shadowOffset; padding.bottom = shadowSize + shadowOffset;
    }

    property string loadedStyle: ""

    function loadStyle() {
        var target = isGlassFrame ? "glass" : "islands";
        if (loadedStyle === target && styleLoader.status === Loader.Ready) return;
        loadedStyle = target;
        styleLoader.setSource(
            isGlassFrame ? "GlassFrame.qml" : "IslandsFrame.qml",
            { root: root, deco: decoration }
        );
    }

    function readSetting(key, fallback) {
        if (typeof decoration.readConfig === "function") {
            return decoration.readConfig(key, fallback);
        }
        if (blurLoader.item && typeof blurLoader.item.readConfig === "function") {
            return blurLoader.item.readConfig(key, fallback);
        }
        return fallback;
    }

    function reloadConfig() {
        frameStyle = parseStyle(readSetting("style", "islands"));
        hideInactive = parseBool(readSetting("hideInactive", false), false);
        var schemeVal = String(readSetting("scheme", "")).toLowerCase();
        if (schemeVal === "light") {
            lightScheme = true;
        } else if (schemeVal === "dark") {
            lightScheme = false;
        } else {
            // Fall back to active palette luminance when scheme is not explicitly set.
            var c = options.titleBarColor;
            lightScheme = (0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b) > 0.5;
        }
        animationsEnabled = parseBool(readSetting("animations", true), true);
        applyBorders();
        loadStyle();
    }

    Component.onCompleted: reloadConfig()
    onIsGlassFrameChanged: {
        applyBorders();
        loadStyle();
    }

    Connections {
        target: decoration
        ignoreUnknownSignals: true
        function onConfigChanged() { root.reloadConfig() }
    }

    DecorationOptions { id: options; deco: decoration }

    // ---- shadow rings around window body (none when maximised) ----
    Repeater {
        model: root.maxed ? 0 : root.shadowSize
        Rectangle {
            readonly property int i: index + 1
            readonly property real k: 1 - index / root.shadowSize
            readonly property int baseR: root.isGlassFrame ? 24 : 10
            // Islands: the shadow belongs to the window body, not to the empty strip the islands float in.
            readonly property int bodyTop: root.isGlassFrame ? 0 : root.titleHeight
            x: root.px - i; y: root.py + bodyTop - i + root.shadowOffset * k * 0.5
            width: root.winW + 2 * i; height: root.winH - bodyTop + 2 * i
            color: "transparent"
            border.width: 1
            border.color: Qt.rgba(0, 0, 0, (root.active ? 0.05 : 0.025) * k * k)
            radius: baseR + i
        }
    }

    // ---- KWin title area (window coordinates: top 3 px resize, every row below moves) ----
    Item {
        id: titleRect
        x: 0; y: root.maxed ? 0 : root.resizeStrip
        width: root.winW; height: root.titleHeight - y
        Component.onCompleted: decoration.installTitleItem(titleRect)
    }

    // ---- active style view (Islands or Glass frame) ----
    Loader {
        id: styleLoader
        anchors.fill: parent
        onLoaded: blurLoader.syncBlur()
    }

    // ---- accent border: outside the window, no pointer events ----
    // A tiled window has a panel or no screen beyond some of its sides: there the line lies on the frame, so it
    // comes after the frame's own drawing.
    Rectangle {
        id: accentBorder
        visible: !root.maxed
        enabled: false
        readonly property color frameInk: root.lightScheme ? Qt.rgba(0x18/255, 0x18/255, 0x1A/255, 1) : Qt.rgba(0xF2/255, 0xF2/255, 0xF4/255, 1)
        readonly property color baseColor: root.accentAvailable ? root.accentColor : frameInk
        readonly property int bodyTop: root.isGlassFrame ? 0 : root.titleHeight
        // Islands leaves the program its own square corners: a rounder line would break off at each of them.
        readonly property int corner: root.isGlassFrame ? 24 : 0
        function out(side) { return root.isGlassFrame && (root.tiledSides & side) ? 0 : 2 }
        x: root.px - out(Qt.LeftEdge)
        y: root.py + bodyTop - out(Qt.TopEdge)
        width: root.winW + out(Qt.LeftEdge) + out(Qt.RightEdge)
        height: root.winH - bodyTop + out(Qt.TopEdge) + out(Qt.BottomEdge)
        radius: root.maxed ? 0 : corner + 2
        color: "transparent"
        border.width: 2
        border.color: Qt.rgba(baseColor.r, baseColor.g, baseColor.b, root.active ? 1.0 : 0.55)
    }

    // ---- optional C++ GlassRegion blur shape (never a hard import so frame loads without it) ----
    Loader {
        id: blurLoader
        source: "GlassRegionBridge.qml"
        onLoaded: {
            root.reloadConfig();
            syncBlur();
        }
        onStatusChanged: {
            if (status === Loader.Error) {
                // Gracefully continue without blur when the C++ plugin is absent.
            }
        }
        function syncBlur() {
            if (!item) return;
            item.rects = (styleLoader.item && styleLoader.item.blurRects) ? styleLoader.item.blurRects : [];
        }
    }

    Connections {
        target: styleLoader.item
        ignoreUnknownSignals: true
        function onBlurRectsChanged() { blurLoader.syncBlur() }
    }
    onFrameStyleChanged: blurLoader.syncBlur()
    onHideInactiveChanged: blurLoader.syncBlur()
}
