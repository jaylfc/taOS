// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

Canvas {
    property string kind: ""
    property color color: Theme.text
    width: 16; height: 16
    antialiasing: true
    onColorChanged: requestPaint()
    onKindChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.clearRect(0, 0, width, height)
        ctx.strokeStyle = color
        ctx.lineWidth = 1.4
        ctx.lineCap = "round"
        ctx.lineJoin = "round"
        ctx.beginPath()
        if (kind === "moon") {
            ctx.arc(8.5, 8, 4.8, 0.7, 5.2)
            ctx.arc(10.5, 6.8, 3.6, 4.5, 1.3, true)
        } else if (kind === "sun") {
            ctx.arc(8, 8, 3.0, 0, Math.PI * 2)
            for (var i = 0; i < 8; ++i) {
                var a = i * Math.PI / 4
                ctx.moveTo(8 + Math.cos(a) * 4.8, 8 + Math.sin(a) * 4.8)
                ctx.lineTo(8 + Math.cos(a) * 6.5, 8 + Math.sin(a) * 6.5)
            }
        } else if (kind === "display") {
            ctx.rect(2.2, 3.0, 11.6, 8.0)
            ctx.moveTo(6.0, 13.2); ctx.lineTo(10.0, 13.2)
            ctx.moveTo(8.0, 11.0); ctx.lineTo(8.0, 13.2)
        } else if (kind === "shot") {
            ctx.moveTo(2.5, 5.5); ctx.lineTo(2.5, 2.5); ctx.lineTo(5.5, 2.5)
            ctx.moveTo(10.5, 2.5); ctx.lineTo(13.5, 2.5); ctx.lineTo(13.5, 5.5)
            ctx.moveTo(13.5, 10.5); ctx.lineTo(13.5, 13.5); ctx.lineTo(10.5, 13.5)
            ctx.moveTo(5.5, 13.5); ctx.lineTo(2.5, 13.5); ctx.lineTo(2.5, 10.5)
            ctx.moveTo(9.8, 8); ctx.arc(8, 8, 1.8, 0, Math.PI * 2)
        } else if (kind === "lock") {
            ctx.rect(3.5, 7.2, 9.0, 6.5)
            ctx.moveTo(5.5, 7.2); ctx.lineTo(5.5, 5.2)
            ctx.arc(8.0, 5.2, 2.5, Math.PI, 0)
            ctx.lineTo(10.5, 7.2)
        } else {
            ctx.arc(8, 8, 2.5, 0, Math.PI * 2)
            for (var j = 0; j < 6; ++j) {
                var b = j * Math.PI / 3
                ctx.moveTo(8 + Math.cos(b) * 4.2, 8 + Math.sin(b) * 4.2)
                ctx.lineTo(8 + Math.cos(b) * 6.2, 8 + Math.sin(b) * 6.2)
            }
        }
        ctx.stroke()
    }
}
