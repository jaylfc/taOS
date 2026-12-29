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
    property bool onPill: false

    readonly property bool hasMetrics: typeof Metrics !== "undefined" && Metrics !== null
    readonly property int labelPx: Math.max(Dock.minText, 11, Math.round(Theme.fontSize * 14 / 13))
    readonly property real sharp: Math.max(1, Dock.unit)   // pictures are made at the size they end up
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

    // A Canvas is a bitmap: it is made at the size it ends up (`sharp` times its box) and scaled back into the box, so
    // a large dock does not blur it.
    component RingGauge: Item {
        id: rg
        property int percent: 0
        property color arcColor: Theme.accent
        property real strokeW: 2.6
        signal painted()
        readonly property color trackColor: mf.trackC   // a theme change can leave the arc's colour and still change the track
        onPercentChanged: pic.requestPaint()
        onArcColorChanged: pic.requestPaint()
        onTrackColorChanged: pic.requestPaint()
        Canvas {
            id: pic
            width: rg.width * mf.sharp
            height: rg.height * mf.sharp
            scale: 1 / mf.sharp
            transformOrigin: Item.TopLeft
            antialiasing: true
            onWidthChanged: requestPaint()
            onPainted: rg.painted()
            onPaint: {
                var ctx = getContext("2d");
                ctx.reset();
                ctx.scale(mf.sharp, mf.sharp);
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

    readonly property int waiting: hasMetrics ? Metrics.agentsWaiting : 0

    // While an agent waits for an answer the agents island turns amber.
    Rectangle {
        objectName: "metricAgentsWaiting"
        visible: mf.metricId === "agents" && mf.waiting > 0 && !mf.onPill   // on islands the whole island does (Dock.qml)
        anchors.fill: parent
        radius: height / 2
        color: "transparent"
        border.width: 2
        border.color: Theme.attention
        Rectangle { anchors.fill: parent; radius: parent.radius; color: Theme.attention; opacity: 0.2 }
    }

    // 1. Agents island: robot icon, count, "working" (or "waiting"), and 9x9 radius-3 squares (full accent = busy,
    // weaker = idle, amber = waiting).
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
            sourceSize: Qt.size(Math.round(44 * mf.sharp), Math.round(44 * mf.sharp))
            fillMode: Image.PreserveAspectFit
            smooth: true

            // Where the count has no room (side dock, folded island): a badge on the icon while somebody waits.
            Rectangle {
                objectName: "metricAgentsBadge"
                visible: mf.waiting > 0 && (mf.vertical || Dock.agentsCompact)
                anchors.right: parent.right   // a longer number grows inwards, clear of the amber ring
                anchors.rightMargin: -4
                anchors.top: parent.top
                anchors.topMargin: -5
                width: Math.max(height, badgeText.implicitWidth + 6)
                height: badgeText.implicitHeight
                radius: height / 2
                color: Theme.attention
                Text {
                    id: badgeText
                    objectName: "metricAgentsBadgeText"
                    anchors.centerIn: parent
                    text: mf.waiting > 9 ? "9+" : String(mf.waiting)
                    textFormat: Text.PlainText
                    color: Theme.attentionText
                    font.family: Theme.fontStack
                    font.pixelSize: Math.max(Dock.minText, 10)
                    font.weight: Font.Bold
                    Accessible.ignored: true   // the island's name says it
                }
            }
        }
        Text {
            objectName: "metricAgentsCount"
            visible: !mf.vertical && !Dock.agentsCompact
            anchors.verticalCenter: parent.verticalCenter
            text: mf.hasMetrics ? String(mf.waiting > 0 ? mf.waiting : Metrics.agentsWorking) : "0"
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
            text: mf.waiting > 0 ? qsTr("waiting") : qsTr("working")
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
                    required property int index
                    // the waiting ones are the first of those that are not working
                    readonly property int quiet: index - Metrics.agentStates.filter(s => s).length
                    readonly property bool waits: !modelData && quiet >= 0 && quiet < mf.waiting
                    width: 9; height: 9
                    radius: 3
                    color: waits ? Theme.attention : Theme.accent
                    opacity: modelData || waits ? 1.0 : 0.25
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
        Item {
            id: spark
            objectName: "metricCpuSpark"
            visible: !mf.vertical
            anchors.verticalCenter: parent.verticalCenter
            width: 54; height: 18
            readonly property var pts: mf.hasMetrics ? Metrics.cpuHistory : []
            onPtsChanged: line.requestPaint()
            Canvas {   // made at its final size, as the rings are
                id: line
                width: spark.width * mf.sharp
                height: spark.height * mf.sharp
                scale: 1 / mf.sharp
                transformOrigin: Item.TopLeft
                antialiasing: true
                onWidthChanged: requestPaint()
                onPaint: {
                    var ctx = getContext("2d");
                    ctx.reset();
                    ctx.scale(mf.sharp, mf.sharp);
                    var pts = spark.pts;
                    if (!pts || pts.length < 2) return;
                    ctx.strokeStyle = Theme.accent;
                    ctx.lineWidth = 1.7;
                    ctx.lineCap = "round";
                    ctx.lineJoin = "round";
                    ctx.beginPath();
                    var n = pts.length;
                    for (var i = 0; i < n; ++i) {
                        var x = 1 + (spark.width - 2) * (i / (n - 1));
                        var v = Math.max(0, Math.min(100, Number(pts[i])));
                        var y = spark.height - 2 - (spark.height - 4) * (v / 100.0);
                        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
                    }
                    ctx.stroke();
                }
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
            objectName: "metricMemoryRing"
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
