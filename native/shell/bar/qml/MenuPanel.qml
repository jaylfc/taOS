// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Bar

// The frosted panel, same recipe as the login screen's glass: a tint, a veil
// that is strongest at the top edge, a one pixel highlight and a hairline.
// The compositor does not blur behind layer surfaces yet, so the tint is
// denser than the greeter's; if it ever blurs, lower `tintAlpha`.
Item {
    id: gp
    objectName: "glassPanel"
    property real radius: Math.round((14) * Theme.radiusScale)
    readonly property bool blurred: Theme.compositorBlur && Theme.barSurface === "translucent"
    property real tintAlpha: Theme.variant === "light" ? 0.90 : 0.86
    readonly property bool dark: Theme.variant !== "light"

    // Soft drop shadow, painted from a rounded rect so it follows the corners.
    // MultiEffect draws its source as well. With real blur that opaque copy would hide the glass, so the mask cuts the
    // panel out and only the shadow around it stays. The source has its own margin: source and mask are the same picture.
    Item {
        id: shadowSource
        anchors.fill: parent
        anchors.margins: -48
        visible: false
        layer.enabled: true
        Rectangle { anchors.fill: parent; anchors.margins: 48; radius: gp.radius; color: Theme.ground }
    }
    MultiEffect {
        anchors.fill: shadowSource
        source: shadowSource
        autoPaddingEnabled: false
        shadowColor: "black"
        shadowOpacity: Math.min(1, (gp.dark ? 0.45 : 0.28) * Theme.shadowStrength)
        shadowEnabled: Theme.shadowStrength > 0
        shadowBlur: 1.0
        shadowVerticalOffset: 10
        maskEnabled: gp.blurred
        maskSource: shadowSource
        maskInverted: true
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
    }
    Rectangle {
        anchors.fill: parent
        radius: gp.radius
        color: gp.blurred ? "transparent" : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, gp.tintAlpha)
        gradient: gp.blurred ? menuBlurGrad : null
        Gradient {
            id: menuBlurGrad
            GradientStop { position: 0.0; color: Theme.glassBlurTop }
            GradientStop { position: 1.0; color: Theme.glassBlurBottom }
        }
    }
    Rectangle {
        visible: !gp.blurred
        anchors.fill: parent
        radius: gp.radius
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.glassVeil }
            GradientStop { position: 1.0; color: Qt.rgba(Theme.glassVeil.r, Theme.glassVeil.g, Theme.glassVeil.b, Theme.glassVeil.a * 0.22) }
        }
    }
    Rectangle {
        height: 1
        y: 1
        x: gp.radius * 0.6
        width: Math.max(0, gp.width - gp.radius * 1.2)
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.5; color: Theme.glassHighlight }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }
    Rectangle {
        visible: !gp.blurred
        anchors.fill: parent
        radius: gp.radius
        color: "transparent"
        border.width: Theme.borderWidth
        border.color: Theme.glassStroke
    }
    Canvas {
        visible: gp.blurred && Theme.borderWidth > 0
        anchors.fill: parent
        antialiasing: true
        readonly property color topC: Theme.glassRimTop
        readonly property color botC: Theme.glassRimBottom
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onTopCChanged: requestPaint()
        onBotCChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);
            if (width <= 1 || height <= 1) return;
            var x = 0.5, y = 0.5, w = width - 1, h = height - 1;
            var r = Math.max(0, Math.min(gp.radius, Math.min(w, h) / 2));
            ctx.beginPath();
            if (r > 0) {
                ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.arcTo(x + w, y, x + w, y + r, r);
                ctx.lineTo(x + w, y + h - r); ctx.arcTo(x + w, y + h, x + w - r, y + h, r);
                ctx.lineTo(x + r, y + h); ctx.arcTo(x, y + h, x, y + h - r, r);
                ctx.lineTo(x, y + r); ctx.arcTo(x, y, x + r, y, r);
            } else {
                ctx.rect(x, y, w, h);
            }
            ctx.closePath();
            var grad = ctx.createLinearGradient(0, 0, 0, height);
            grad.addColorStop(0.0, topC);
            grad.addColorStop(1.0, botC);
            ctx.lineWidth = 1;
            ctx.strokeStyle = grad;
            ctx.stroke();
        }
    }
}
