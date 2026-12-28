// SPDX-License-Identifier: AGPL-3.0-or-later
// A line graph of the last samples (two minutes at the 2 s cadence): 2 px line, a light fill when there is one
// line, a dot at the newest sample. It draws what the engine hands it and keeps no history itself. It repaints
// when the samples change (not on every tick) and never while the window is hidden. `title` and `format` give
// the text equivalent read by assistive technology.
import QtQuick
import Taos.Apps 1.0

Item {
    id: g
    property var values: []
    property var values2: []
    property string title: ""
    property string title2: ""
    property real maxValue: 100          // 0 = scale to the data
    property int samples: 60
    property var format: function (v) { return Math.round(v) + " %" }
    property int paints: 0
    readonly property bool seen: !!Window.window && Window.window.visible && Window.window.visibility !== Window.Minimized
    readonly property string signature: (values || []).join(",") + "|" + (values2 || []).join(",")
    implicitHeight: Look.chartHeight
    implicitWidth: 240

    readonly property string summary: {
        function part(vals, name) {
            if (!vals || vals.length === 0)
                return qsTr("%1: no samples yet").arg(name)
            var sum = 0, peak = 0
            for (var i = 0; i < vals.length; ++i) { sum += vals[i]; peak = Math.max(peak, vals[i]) }
            return qsTr("%1: now %2, average %3, peak %4").arg(name).arg(g.format(vals[vals.length - 1]))
                   .arg(g.format(sum / vals.length)).arg(g.format(peak))
        }
        var s = part(g.values, g.title)
        if (g.title2.length > 0)
            s += ". " + part(g.values2, g.title2)
        return s
    }
    Accessible.role: Accessible.Graphic
    Accessible.name: qsTr("%1 graph").arg(title)
    Accessible.description: summary

    function repaint() { if (seen) cv.requestPaint() }
    onSignatureChanged: repaint()
    onSeenChanged: repaint()
    Connections {
        target: Look
        function onChart1Changed() { g.repaint() }
        function onChart2Changed() { g.repaint() }
        function onGroundChanged() { g.repaint() }
    }

    Canvas {
        id: cv
        // the dot at the newest sample stands proud of the plot
        anchors { fill: parent; margins: -5 }
        renderStrategy: Canvas.Cooperative
        onWidthChanged: g.repaint()
        onHeightChanged: g.repaint()
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            var w = width - 10, h = height - 10
            if (w < 4 || h < 4) return
            g.paints += 1
            ctx.translate(5, 5)
            ctx.lineWidth = 1
            ctx.strokeStyle = Look.hairline
            ctx.beginPath(); ctx.moveTo(0, h - 0.5); ctx.lineTo(w, h - 0.5); ctx.stroke()
            var all = [g.values || [], g.values2 || []], mx = g.maxValue
            if (mx <= 0) {
                for (var a = 0; a < 2; ++a)
                    for (var m = 0; m < all[a].length; ++m) mx = Math.max(mx, all[a][m])
                mx = mx <= 0 ? 1 : mx * 1.2
            }
            var step = w / Math.max(1, g.samples - 1)
            var single = g.title2.length === 0
            function draw(vals, col) {
                var n = vals.length
                if (n === 0) return
                var px = [], py = []
                for (var i = 0; i < n; ++i) {
                    px.push(w - (n - 1 - i) * step)
                    py.push(h - 2 - Math.min(Math.max(vals[i], 0), mx) / mx * (h - 4))
                }
                ctx.beginPath()
                ctx.moveTo(px[0], py[0])
                for (var j = 1; j < n; ++j) {
                    var mid = (px[j - 1] + px[j]) / 2
                    ctx.bezierCurveTo(mid, py[j - 1], mid, py[j], px[j], py[j])
                }
                ctx.lineJoin = "round"; ctx.lineCap = "round"
                ctx.lineWidth = 2
                ctx.strokeStyle = col
                ctx.stroke()
                if (single && n > 1) {
                    ctx.lineTo(px[n - 1], h); ctx.lineTo(px[0], h); ctx.closePath()
                    ctx.fillStyle = Look.tint(col, 0.13)
                    ctx.fill()
                }
                ctx.beginPath(); ctx.arc(px[n - 1], py[n - 1], 4, 0, Math.PI * 2)
                ctx.fillStyle = col; ctx.fill()
                ctx.strokeStyle = Look.ground; ctx.stroke()
            }
            draw(all[0], Look.chart1)
            draw(all[1], Look.chart2)
        }
    }
}
