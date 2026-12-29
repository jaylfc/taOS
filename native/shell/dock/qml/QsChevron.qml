// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

Canvas {
    property int direction: 1   // 1 = right, -1 = left
    property color color: Theme.textSecondary
    width: 12; height: 12
    antialiasing: true
    onColorChanged: requestPaint()
    onDirectionChanged: requestPaint()
    onPaint: {
        var ctx = getContext("2d")
        ctx.clearRect(0, 0, width, height)
        ctx.strokeStyle = color
        ctx.lineWidth = 1.6
        ctx.lineCap = "round"
        ctx.lineJoin = "round"
        ctx.beginPath()
        if (direction > 0) {
            ctx.moveTo(4.2, 2.6); ctx.lineTo(7.8, 6.0); ctx.lineTo(4.2, 9.4)
        } else {
            ctx.moveTo(7.8, 2.6); ctx.lineTo(4.2, 6.0); ctx.lineTo(7.8, 9.4)
        }
        ctx.stroke()
    }
}
