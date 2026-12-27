// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Dock

// Status island inside the dock's System zone: thin 1.6-stroke line glyphs on a 24x24 grid drawn at 18x18 px
// (matching mock/src/page.html const P for eth, wifi, snd, bt, bat). Unreadable marks are omitted (never "--").
Item {
    id: st
    property bool vertical: false
    readonly property string fontFamily: Theme.fontStack
    readonly property color ink: Theme.text
    readonly property color mutedInk: Theme.textSecondary
    readonly property bool hasNet: typeof Network !== "undefined" && Network !== null
    readonly property bool showNet: hasNet && Network.kind !== ""
    readonly property bool hasAudio: typeof Audio !== "undefined" && Audio !== null
    readonly property bool showAudio: hasAudio && Audio.hasOutput
    readonly property bool hasBt: typeof Bluetooth !== "undefined" && Bluetooth !== null
    readonly property bool showBt: hasBt && Bluetooth.available && Bluetooth.powered
    readonly property bool hasBattery: typeof Battery !== "undefined" && Battery !== null
    readonly property bool showBattery: hasBattery && Battery.present
    readonly property int labelPx: Math.max(11, Math.round(Theme.fontSize))

    component LineGlyph: Item {
        id: g
        property string svgPath: ""
        property color color: st.ink
        width: 18
        height: 18
        Shape {
            width: 24
            height: 24
            scale: g.width / 24.0
            transformOrigin: Item.TopLeft
            antialiasing: true
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: g.color
                strokeWidth: 1.6
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: g.svgPath }
            }
        }
    }

    readonly property string ethPath: "M4 4h16v11h-4v4H8v-4H4zM8 4v4M12 4v4M16 4v4"
    readonly property string wifiPath: "M2 9a15 15 0 0 1 20 0M5.5 12.8a10 10 0 0 1 13 0M9 16.4a5 5 0 0 1 6 0M12 20h.01"
    readonly property string sndPath: "M4 9v6h4l5 4V5L8 9zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"
    readonly property string mutePath: "M4 9v6h4l5 4V5L8 9zM16 9l5 6M21 9l-5 6"
    readonly property string btPath: "M7 7l10 10-5 4V3l5 4L7 17"
    readonly property string batPath: "M3 8h15v8H3zM21 11v2"

    // Horizontal layout (bottom dock): network, volume icon, volume number (semibold), Bluetooth, optional battery.
    Row {
        id: hRow
        objectName: st.vertical ? "statusHorizontalHidden" : "statusContent"
        visible: !st.vertical
        anchors.centerIn: parent
        spacing: 10

        LineGlyph {
            anchors.verticalCenter: parent.verticalCenter
            visible: st.showNet
            svgPath: (st.hasNet && Network.kind === "ethernet") ? st.ethPath : st.wifiPath
            color: (st.hasNet && Network.kind === "offline") ? st.mutedInk : st.ink
        }

        Row {
            visible: st.showAudio
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            LineGlyph {
                anchors.verticalCenter: parent.verticalCenter
                svgPath: (st.hasAudio && Audio.muted) ? st.mutePath : st.sndPath
                color: (st.hasAudio && Audio.muted) ? st.mutedInk : st.ink
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: st.showAudio ? (Audio.muted ? qsTr("Mute") : (Audio.percent + " %")) : ""
                color: (st.showAudio && Audio.muted) ? st.mutedInk : st.ink
                font.family: st.fontFamily
                font.pixelSize: st.labelPx
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
                renderType: Text.NativeRendering
            }
        }

        LineGlyph {
            anchors.verticalCenter: parent.verticalCenter
            visible: st.showBt
            svgPath: st.btPath
            color: st.ink
        }

        Row {
            visible: st.showBattery
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            LineGlyph {
                anchors.verticalCenter: parent.verticalCenter
                svgPath: st.batPath
                color: (st.hasBattery && Battery.percent <= 20 && !Battery.charging) ? Theme.danger : st.ink
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: st.hasBattery ? (Battery.percent + " %") : ""
                color: (st.hasBattery && Battery.percent <= 20 && !Battery.charging) ? Theme.danger : st.mutedInk
                font.family: st.fontFamily
                font.pixelSize: st.labelPx
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
                renderType: Text.NativeRendering
            }
        }
    }

    // Stacked vertical layout (left/right side dock): fits inside small/medium/large cross width.
    Column {
        id: vCol
        objectName: st.vertical ? "statusContent" : "statusVerticalHidden"
        visible: st.vertical
        anchors.centerIn: parent
        spacing: st.height < 38 ? 1 : 2
        scale: (implicitWidth > 0 && implicitHeight > 0 && st.width > 0 && st.height > 0)
               ? Math.min(1.0, (st.width - 2) / implicitWidth, (st.height - 2) / implicitHeight) : 1.0

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 4
            LineGlyph {
                width: 15; height: 15
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showNet
                svgPath: (st.hasNet && Network.kind === "ethernet") ? st.ethPath : st.wifiPath
                color: (st.hasNet && Network.kind === "offline") ? st.mutedInk : st.ink
            }
            LineGlyph {
                width: 15; height: 15
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showAudio
                svgPath: (st.hasAudio && Audio.muted) ? st.mutePath : st.sndPath
                color: (st.hasAudio && Audio.muted) ? st.mutedInk : st.ink
            }
        }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 4
            LineGlyph {
                width: 15; height: 15
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showBt
                svgPath: st.btPath
                color: st.ink
            }
            LineGlyph {
                width: 15; height: 15
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showBattery
                svgPath: st.batPath
                color: (st.hasBattery && Battery.percent <= 20 && !Battery.charging) ? Theme.danger : st.ink
            }
            Text {
                visible: !st.showBt && !st.showBattery && st.showAudio
                anchors.verticalCenter: parent.verticalCenter
                text: st.showAudio ? (Audio.muted ? qsTr("Mute") : (Audio.percent + " %")) : ""
                color: (st.showAudio && Audio.muted) ? st.mutedInk : st.ink
                font.family: st.fontFamily
                font.pixelSize: Math.max(9, st.labelPx - 1)
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
                renderType: Text.NativeRendering
            }
        }
    }
}
