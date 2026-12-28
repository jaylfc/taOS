// SPDX-License-Identifier: AGPL-3.0-or-later
// 1 px rounded rectangle rim whose opacity fades from rimTop at the top edge
// to rimBottom at the bottom edge, with transparent interior so it never
// brightens the semi-transparent glass behind it.
import QtQuick

Canvas {
    id: rim
    property real radius: 0
    property color rimTop: Qt.rgba(1, 1, 1, 0.36)
    property color rimBottom: Qt.rgba(1, 1, 1, 0.10)

    antialiasing: true
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onRadiusChanged: requestPaint()
    onRimTopChanged: requestPaint()
    onRimBottomChanged: requestPaint()

    onPaint: {
        var ctx = getContext("2d");
        ctx.clearRect(0, 0, width, height);
        if (width <= 1 || height <= 1) return;

        var x = 0.5, y = 0.5;
        var w = width - 1, h = height - 1;
        var r = Math.max(0, Math.min(radius, Math.min(w, h) / 2));

        ctx.beginPath();
        if (r > 0) {
            ctx.moveTo(x + r, y);
            ctx.lineTo(x + w - r, y);
            ctx.arcTo(x + w, y, x + w, y + r, r);
            ctx.lineTo(x + w, y + h - r);
            ctx.arcTo(x + w, y + h, x + w - r, y + h, r);
            ctx.lineTo(x + r, y + h);
            ctx.arcTo(x, y + h, x, y + h - r, r);
            ctx.lineTo(x, y + r);
            ctx.arcTo(x, y, x + r, y, r);
        } else {
            ctx.rect(x, y, w, h);
        }
        ctx.closePath();

        var grad = ctx.createLinearGradient(0, 0, 0, height);
        grad.addColorStop(0.0, rimTop);
        grad.addColorStop(1.0, rimBottom);
        ctx.lineWidth = 1;
        ctx.strokeStyle = grad;
        ctx.stroke();
    }
}
