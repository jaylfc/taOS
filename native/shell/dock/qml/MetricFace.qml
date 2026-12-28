// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Dock

// Measuring island faces for agents, processor (cpu), memory, AI limits (limits), and disk.
// Exact sizes and strokes from mock/src/page.html; all colours from Theme tokens only.
Item {
    id: mf
    property string metricId: ""
    property bool vertical: false

    readonly property bool hasMetrics: typeof Metrics !== "undefined" && Metrics !== null
    readonly property int labelPx: Math.max(11, Math.round(Theme.fontSize * 14 / 13))
    readonly property color ink: Theme.text
    readonly property color mutedInk: Theme.textSecondary
    readonly property color trackC: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, Theme.variant === "light" ? 0.14 : 0.18)
    readonly property string iconVer: (Theme.variant === "light" ? "light" : "dark") + "-" + Dock.iconRevision

    readonly property string cpuPath: "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4"
    readonly property string diskPath: "M4 13h16v6H4zM4 13l3-8h10l3 8M16 16h.01"

    component LineGlyph: Item {
        id: lg
        property string svgPath: ""
        property color color: mf.ink
        width: 18; height: 18
        Shape {
            width: 24; height: 24
            scale: lg.width / 24.0
            transformOrigin: Item.TopLeft
            antialiasing: true
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: lg.color
                strokeWidth: 1.6
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: lg.svgPath }
            }
        }
    }

    component RingGauge: Canvas {
        id: rg
        property int percent: 0
        property color arcColor: Theme.accent
        property real strokeW: 2.6
        readonly property color trackColor: mf.trackC   // a theme change can leave the arc's colour and still change the track
        antialiasing: true
        onPercentChanged: requestPaint()
        onArcColorChanged: requestPaint()
        onTrackColorChanged: requestPaint()
        onWidthChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);
            var cx = width / 2, cy = height / 2;
            var r = Math.max(2, Math.min(width, height) / 2 - strokeW);
            ctx.lineWidth = strokeW;
            ctx.lineCap = "round";
            ctx.beginPath();
            ctx.arc(cx, cy, r, 0, Math.PI * 2);
            ctx.strokeStyle = trackColor;
            ctx.stroke();
            var p = Math.max(0, Math.min(100, percent)) / 100.0;
            if (p > 0) {
                ctx.beginPath();
                ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * p);
                ctx.strokeStyle = arcColor;
                ctx.stroke();
            }
        }
    }

    // 1. Agents island: robot icon, count, "working", and 9x9 radius-3 squares (full accent = busy, weaker = idle).
    Row {
        objectName: "metricAgentsRow"
        visible: mf.metricId === "agents"
        anchors.centerIn: parent
        spacing: 8

        Image {
            objectName: "metricAgentsIcon"
            anchors.verticalCenter: parent.verticalCenter
            width: 22; height: 22
            source: mf.metricId === "agents" ? ("image://dockicon/my.taos.agents?v=" + mf.iconVer) : ""
            sourceSize: Qt.size(44, 44)
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
        Text {
            objectName: "metricAgentsCount"
            visible: !mf.vertical && !Dock.agentsCompact
            anchors.verticalCenter: parent.verticalCenter
            text: mf.hasMetrics ? String(Metrics.agentsWorking) : "0"
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: mf.labelPx
            font.weight: Font.DemiBold
            color: mf.ink
        }
        Text {
            objectName: "metricAgentsLabel"
            visible: !mf.vertical && !Dock.agentsCompact
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("working")
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: mf.labelPx
            font.weight: Font.Normal
            color: mf.mutedInk
        }
        Row {
            objectName: "metricAgentsSquares"
            visible: !mf.vertical && !Dock.agentsCompact
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Repeater {
                model: mf.hasMetrics ? Metrics.agentStates : []
                delegate: Rectangle {
                    required property var modelData
                    width: 9; height: 9
                    radius: 3
                    color: Theme.accent
                    opacity: modelData ? 1.0 : 0.25
                }
            }
        }
    }

    // 2. Processor island: cpu icon, percent, and sparkline of recent samples.
    Row {
        objectName: "metricCpuRow"
        visible: mf.metricId === "cpu"
        anchors.centerIn: parent
        spacing: 8

        LineGlyph {
            anchors.verticalCenter: parent.verticalCenter
            svgPath: mf.cpuPath
            color: mf.ink
        }
        Text {
            objectName: "metricCpuText"
            visible: !mf.vertical
            anchors.verticalCenter: parent.verticalCenter
            text: (mf.hasMetrics ? Metrics.cpuPercent : 0) + " %"
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: mf.labelPx
            font.weight: Font.DemiBold
            color: mf.ink
        }
        Canvas {
            objectName: "metricCpuSpark"
            visible: !mf.vertical
            anchors.verticalCenter: parent.verticalCenter
            width: 54; height: 18
            antialiasing: true
            readonly property var pts: mf.hasMetrics ? Metrics.cpuHistory : []
            onPtsChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);
                if (!pts || pts.length < 2) return;
                ctx.strokeStyle = Theme.accent;
                ctx.lineWidth = 1.7;
                ctx.lineCap = "round";
                ctx.lineJoin = "round";
                ctx.beginPath();
                var n = pts.length;
                for (var i = 0; i < n; ++i) {
                    var x = 1 + (width - 2) * (i / (n - 1));
                    var v = Math.max(0, Math.min(100, Number(pts[i])));
                    var y = height - 2 - (height - 4) * (v / 100.0);
                    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
                }
                ctx.stroke();
            }
        }
    }

    // 3. Memory island: ring, percent, used GB in secondary text colour.
    Row {
        objectName: "metricMemoryRow"
        visible: mf.metricId === "memory"
        anchors.centerIn: parent
        spacing: 8

        RingGauge {
            anchors.verticalCenter: parent.verticalCenter
            width: 24; height: 24
            percent: mf.hasMetrics ? Metrics.memoryPercent : 0
            arcColor: (mf.hasMetrics && Metrics.memoryPercent >= 75) ? Theme.attention : Theme.accent
        }
        Text {
            objectName: "metricMemoryPct"
            visible: !mf.vertical
            anchors.verticalCenter: parent.verticalCenter
            text: (mf.hasMetrics ? Metrics.memoryPercent : 0) + " %"
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: mf.labelPx
            font.weight: Font.DemiBold
            color: mf.ink
        }
        Text {
            objectName: "metricMemoryUsed"
            visible: !mf.vertical
            anchors.verticalCenter: parent.verticalCenter
            text: mf.hasMetrics ? Metrics.memoryUsedText : ""
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: mf.labelPx
            font.weight: Font.Normal
            color: mf.mutedInk
        }
    }

    // 4. AI limits island: ring(s) only, matching mock/src/page.html.
    Item {
        objectName: "metricLimitsItem"
        visible: mf.metricId === "limits"
        anchors.centerIn: parent
        width: 26; height: 26

        RingGauge {
            objectName: "metricLimitsOuter"
            anchors.fill: parent
            percent: mf.hasMetrics ? Metrics.limitsPrimaryPercent : 0
            arcColor: (mf.hasMetrics && Metrics.limitsPrimaryPercent < 45) ? Theme.attention : Theme.accent
            strokeW: 2.6
        }
        RingGauge {
            objectName: "metricLimitsInner"
            visible: mf.hasMetrics && Metrics.limitsSecondaryPercent >= 0
            anchors.centerIn: parent
            width: 14; height: 14
            percent: mf.hasMetrics ? Metrics.limitsSecondaryPercent : 0
            arcColor: (mf.hasMetrics && Metrics.limitsSecondaryPercent < 45) ? Theme.attention : Theme.accent
            strokeW: 2.2
        }
    }

    // 5. Disk island: icon, free space, "free".
    Row {
        objectName: "metricDiskRow"
        visible: mf.metricId === "disk"
        anchors.centerIn: parent
        spacing: 8

        LineGlyph {
            anchors.verticalCenter: parent.verticalCenter
            svgPath: mf.diskPath
            color: mf.ink
        }
        Text {
            objectName: "metricDiskFree"
            visible: !mf.vertical
            anchors.verticalCenter: parent.verticalCenter
            text: mf.hasMetrics ? Metrics.diskFreeText : ""
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: mf.labelPx
            font.weight: Font.DemiBold
            color: mf.ink
        }
        Text {
            objectName: "metricDiskLabel"
            visible: !mf.vertical
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("free")
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: mf.labelPx
            font.weight: Font.Normal
            color: mf.mutedInk
        }
    }
}
