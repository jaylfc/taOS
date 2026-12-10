// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A coffee cup (tsk-6q742s): full (accent) while something keeps the screen awake,
// empty (outline) when the screen can sleep. Shown in the bar's idle indicator.
Item {
    id: icon
    property bool staysOn: false
    width: 22
    height: 20
    readonly property color line: staysOn ? Theme.accent : Theme.textSecondary

    Canvas {
        id: cup
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d");
            ctx.reset();
            ctx.strokeStyle = icon.line;
            ctx.lineWidth = 1.6;
            // cup body (tapered)
            ctx.beginPath();
            ctx.moveTo(3, 5); ctx.lineTo(5, 17); ctx.lineTo(15, 17); ctx.lineTo(17, 5); ctx.closePath();
            ctx.stroke();
            // handle
            ctx.beginPath(); ctx.arc(17.5, 9, 3.4, -Math.PI / 2, Math.PI / 2); ctx.stroke();
            // coffee fill when the screen stays on
            if (icon.staysOn) {
                ctx.fillStyle = icon.line;
                ctx.beginPath();
                ctx.moveTo(5.4, 9); ctx.lineTo(6.6, 15.6); ctx.lineTo(14.4, 15.6); ctx.lineTo(15.6, 9); ctx.closePath();
                ctx.fill();
            }
        }
        Connections { target: icon; function onStaysOnChanged() { cup.requestPaint() } }
    }
}