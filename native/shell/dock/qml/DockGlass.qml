// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Dock

// The dock's glass: tint, veil, drop shadow and hairline (real compositor blur + contrast via GlassRegion when KWin
// advertises them, denser fallback tint otherwise). One strip in dividers/gaps styles, one per zone in pills style.
Item {
    id: glass
    readonly property bool dark: Theme.variant !== "light"
    readonly property bool blurred: Theme.compositorBlur && Theme.dockSurface === "translucent"
    property int customRadius: -1
    property bool shaped: true   // false for a panel: it never takes the shape of a dock attached to the edge
    readonly property int r: Math.round((customRadius >= 0 ? customRadius : Dock.radius) * Theme.radiusScale)
    readonly property bool flatBottom: shaped && Dock.attached && Dock.position === "bottom"
    readonly property bool flatLeft: shaped && Dock.attached && Dock.position === "left"
    readonly property bool flatRight: shaped && Dock.attached && Dock.position === "right"

    // Drop shadow (.g: 0 10px 34px var(--sh)). With real blur, maskInverted cuts the capsule out so the shadow never
    // covers the compositor blur inside it.
    Item {
        id: shadowSource
        anchors.fill: parent
        anchors.margins: -44
        visible: false
        layer.enabled: true
        Rectangle {
            anchors.fill: parent
            anchors.margins: 44
            topLeftRadius: glass.flatLeft ? 0 : glass.r
            bottomLeftRadius: glass.flatLeft || glass.flatBottom ? 0 : glass.r
            topRightRadius: glass.flatRight ? 0 : glass.r
            bottomRightRadius: glass.flatRight || glass.flatBottom ? 0 : glass.r
            color: Theme.ground
        }
    }
    MultiEffect {
        anchors.fill: shadowSource
        source: shadowSource
        autoPaddingEnabled: false
        shadowEnabled: Theme.shadowStrength > 0 && !(glass.shaped && Dock.attached)
        shadowColor: Theme.shadow
        shadowOpacity: Math.min(1, (glass.dark ? 0.42 : 0.16) * Theme.shadowStrength)
        shadowBlur: 1.0
        shadowVerticalOffset: 10
        maskEnabled: glass.blurred
        maskSource: shadowSource
        maskInverted: true
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
    }
    Rectangle {
        anchors.fill: parent
        topLeftRadius: glass.flatLeft ? 0 : glass.r
        bottomLeftRadius: glass.flatLeft || glass.flatBottom ? 0 : glass.r
        topRightRadius: glass.flatRight ? 0 : glass.r
        bottomRightRadius: glass.flatRight || glass.flatBottom ? 0 : glass.r
        color: Theme.dockSurface === "solid" ? Theme.ground : Theme.dockSurface === "raised" ? Theme.surface
               : glass.blurred ? "transparent"
               : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, glass.dark ? 0.86 : 0.90)
        gradient: glass.blurred ? blurGrad : null
        Gradient {
            id: blurGrad
            GradientStop { position: 0.0; color: Theme.glassBlurTop }
            GradientStop { position: 1.0; color: Theme.glassBlurBottom }
        }
        border.width: glass.blurred ? 0 : Theme.borderWidth
        border.color: Theme.dockSurface === "raised" ? Theme.bevelDark : Theme.glassStroke
    }
    Canvas {
        id: blurRim
        visible: glass.blurred && Theme.borderWidth > 0
        anchors.fill: parent
        antialiasing: true
        readonly property color topC: Theme.glassRimTop
        readonly property color botC: Theme.glassRimBottom
        readonly property real rTL: glass.flatLeft ? 0 : glass.r
        readonly property real rTR: glass.flatRight ? 0 : glass.r
        readonly property real rBL: (glass.flatLeft || glass.flatBottom) ? 0 : glass.r
        readonly property real rBR: (glass.flatRight || glass.flatBottom) ? 0 : glass.r
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onTopCChanged: requestPaint()
        onBotCChanged: requestPaint()
        onRTLChanged: requestPaint()
        onRTRChanged: requestPaint()
        onRBLChanged: requestPaint()
        onRBRChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);
            if (width <= 1 || height <= 1) return;
            var x = 0.5, y = 0.5, w = width - 1, h = height - 1;
            var lim = Math.min(w, h) / 2;
            var tl = Math.max(0, Math.min(rTL, lim));
            var tr = Math.max(0, Math.min(rTR, lim));
            var br = Math.max(0, Math.min(rBR, lim));
            var bl = Math.max(0, Math.min(rBL, lim));
            ctx.beginPath();
            ctx.moveTo(x + tl, y);
            ctx.lineTo(x + w - tr, y);
            if (tr > 0) ctx.arcTo(x + w, y, x + w, y + tr, tr); else ctx.lineTo(x + w, y);
            ctx.lineTo(x + w, y + h - br);
            if (br > 0) ctx.arcTo(x + w, y + h, x + w - br, y + h, br); else ctx.lineTo(x + w, y + h);
            ctx.lineTo(x + bl, y + h);
            if (bl > 0) ctx.arcTo(x, y + h, x, y + h - bl, bl); else ctx.lineTo(x, y + h);
            ctx.lineTo(x, y + tl);
            if (tl > 0) ctx.arcTo(x, y, x + tl, y, tl); else ctx.lineTo(x, y);
            ctx.closePath();
            var grad = ctx.createLinearGradient(0, 0, 0, height);
            grad.addColorStop(0.0, topC);
            grad.addColorStop(1.0, botC);
            ctx.lineWidth = 1;
            ctx.strokeStyle = grad;
            ctx.stroke();
        }
    }
    Rectangle {
        visible: Theme.dockSurface === "translucent" && !glass.blurred
        anchors.fill: parent
        radius: glass.r
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.glassVeil }
            GradientStop { position: 1.0; color: Qt.rgba(Theme.glassVeil.r, Theme.glassVeil.g, Theme.glassVeil.b, Theme.glassVeil.a * 0.22) }
        }
    }
}
