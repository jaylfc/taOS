// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// A ring filled to `percent`, clockwise from the top: the memory and AI limits islands and the AI limits panel.
// A Canvas is a bitmap: it is made at the size it ends up (`sharp` times its box) and scaled back into the box, so
// a large dock does not blur it.
Item {
    id: rg
    property int percent: 0
    property color arcColor: Theme.accent
    property real strokeW: 2.6
    property real sharp: Math.max(1, Dock.unit)
    signal painted()
    // a theme change can leave the arc's colour and still change the track
    readonly property color trackColor: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, Theme.variant === "light" ? 0.14 : 0.18)
    onPercentChanged: pic.requestPaint()
    onArcColorChanged: pic.requestPaint()
    onTrackColorChanged: pic.requestPaint()
    Canvas {
        id: pic
        width: rg.width * rg.sharp
        height: rg.height * rg.sharp
        scale: 1 / rg.sharp
        transformOrigin: Item.TopLeft
        antialiasing: true
        onWidthChanged: requestPaint()
        onPainted: rg.painted()
        onPaint: {
            var ctx = getContext("2d");
            ctx.reset();
            ctx.scale(rg.sharp, rg.sharp);
            var cx = rg.width / 2, cy = rg.height / 2;
            var r = Math.max(2, Math.min(rg.width, rg.height) / 2 - rg.strokeW);
            ctx.lineWidth = rg.strokeW;
            ctx.lineCap = "round";
            ctx.beginPath();
            ctx.arc(cx, cy, r, 0, Math.PI * 2);
            ctx.strokeStyle = rg.trackColor;
            ctx.stroke();
            var p = Math.max(0, Math.min(100, rg.percent)) / 100.0;
            if (p > 0) {
                ctx.beginPath();
                ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * p);
                ctx.strokeStyle = rg.arcColor;
                ctx.stroke();
            }
        }
    }
}
