// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// A dock tooltip: its own small surface, sized to the text. Two lines when there is a detail: the name,
// then (smaller, in the secondary colour) where the app runs. No line wraps; the tip takes the widest. A detail
// with line breaks (AI limits: one plan each) is one line each, left-aligned with the name, always as plain text
// (names come from outside). Otherwise the lines are centred.
Rectangle {
    id: tip
    property string text: ""
    property string detail: ""
    readonly property bool several: detail.indexOf("\n") >= 0   // a list reads from the left, the title too
    readonly property bool blurred: Theme.compositorBlur && Theme.dockSurface === "translucent"
    implicitWidth: lines.implicitWidth + 18
    implicitHeight: lines.implicitHeight + 10
    radius: 7
    color: tip.blurred ? "transparent" : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, 0.94)
    gradient: tip.blurred ? tipBlurGrad : null
    Gradient {
        id: tipBlurGrad
        GradientStop { position: 0.0; color: Theme.glassBlurTop }
        GradientStop { position: 1.0; color: Theme.glassBlurBottom }
    }
    border.width: tip.blurred ? 0 : 1
    border.color: Theme.glassStroke
    Canvas {
        visible: tip.blurred && Theme.borderWidth > 0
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
            var r = Math.max(0, Math.min(tip.radius, Math.min(w, h) / 2));
            ctx.beginPath();
            ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.arcTo(x + w, y, x + w, y + r, r);
            ctx.lineTo(x + w, y + h - r); ctx.arcTo(x + w, y + h, x + w - r, y + h, r);
            ctx.lineTo(x + r, y + h); ctx.arcTo(x, y + h, x, y + h - r, r);
            ctx.lineTo(x, y + r); ctx.arcTo(x, y, x + r, y, r);
            ctx.closePath();
            var grad = ctx.createLinearGradient(0, 0, 0, height);
            grad.addColorStop(0.0, topC);
            grad.addColorStop(1.0, botC);
            ctx.lineWidth = 1;
            ctx.strokeStyle = grad;
            ctx.stroke();
        }
    }
    Accessible.role: Accessible.ToolTip
    Accessible.name: detail === "" ? text : text + ", " + detail
    Column {
        id: lines
        anchors.centerIn: parent
        spacing: 1
        Text {
            id: label
            objectName: "tipText"
            x: tip.several ? 0 : (lines.width - width) / 2
            text: tip.text
            textFormat: Text.PlainText
            color: Theme.text
            font.family: Theme.fontStack
            font.pixelSize: 12
        }
        Text {
            objectName: "tipDetail"
            x: tip.several ? 0 : (lines.width - width) / 2
            horizontalAlignment: tip.several ? Text.AlignLeft : Text.AlignHCenter
            visible: tip.detail !== ""
            text: tip.detail
            textFormat: Text.PlainText
            color: Theme.textSecondary
            font.family: label.font.family
            font.pixelSize: label.font.pixelSize - 1
        }
    }
}
