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
    readonly property color dimInk: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, 0.28)
    readonly property bool hasNet: typeof Network !== "undefined" && Network !== null
    readonly property bool showNet: hasNet && Network.kind !== ""
    readonly property bool isWired: hasNet && Network.kind === "wired"
    readonly property bool isOffline: hasNet && Network.kind === "offline"
    readonly property int wifiStrength: hasNet ? Network.strength : 0
    readonly property bool hasAudio: typeof Audio !== "undefined" && Audio !== null
    readonly property bool showAudio: hasAudio && Audio.hasOutput
    readonly property bool hasBt: typeof Bluetooth !== "undefined" && Bluetooth !== null
    readonly property bool showBt: hasBt && Bluetooth.available && Bluetooth.powered
    readonly property bool hasBattery: typeof Battery !== "undefined" && Battery !== null
    readonly property bool showBattery: hasBattery && Battery.present
    // 14 px at default Theme.fontSize (13), scaling proportionally with the user's text size.
    readonly property int labelPx: Math.max(Dock.minText, 11, Math.round(Theme.fontSize * 14 / 13))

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

    component NetGlyph: Item {
        id: ng
        property int px: 18
        width: px
        height: px
        // Wired ethernet jack (exact path from page.html P.eth)
        LineGlyph {
            objectName: "statusNetEth"
            visible: st.isWired
            width: ng.px; height: ng.px
            svgPath: st.ethPath
            color: st.ink
        }
        // Wi-Fi arcs dimmed above measured strength, plus diagonal slash when offline
        Item {
            id: wifiWrap
            objectName: "statusNetWifi"
            visible: !st.isWired
            anchors.fill: parent
            readonly property color activeC: st.isOffline ? st.dimInk : st.ink
            readonly property bool wifiUnknown: !st.isOffline && st.wifiStrength <= 0
            readonly property bool arc1On: !st.isOffline && (wifiUnknown || st.wifiStrength >= 26)
            readonly property bool arc2On: !st.isOffline && (wifiUnknown || st.wifiStrength >= 51)
            readonly property bool arc3On: !st.isOffline && (wifiUnknown || st.wifiStrength >= 76)
            Shape {
                width: 24; height: 24
                scale: ng.px / 24.0
                transformOrigin: Item.TopLeft
                antialiasing: true
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: wifiWrap.activeC; strokeWidth: 1.6; fillColor: "transparent"
                    capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                    PathSvg { path: "M12 20h.01" }
                }
                ShapePath {
                    strokeColor: wifiWrap.arc1On ? st.ink : st.dimInk; strokeWidth: 1.6; fillColor: "transparent"
                    capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                    PathSvg { path: "M9 16.4a5 5 0 0 1 6 0" }
                }
                ShapePath {
                    strokeColor: wifiWrap.arc2On ? st.ink : st.dimInk; strokeWidth: 1.6; fillColor: "transparent"
                    capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                    PathSvg { path: "M5.5 12.8a10 10 0 0 1 13 0" }
                }
                ShapePath {
                    strokeColor: wifiWrap.arc3On ? st.ink : st.dimInk; strokeWidth: 1.6; fillColor: "transparent"
                    capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                    PathSvg { path: "M2 9a15 15 0 0 1 20 0" }
                }
            }
            LineGlyph {
                objectName: "statusNetOfflineSlash"
                visible: st.isOffline
                width: ng.px; height: ng.px
                svgPath: "M3 3l18 18"
                color: st.mutedInk
            }
        }
    }

    readonly property string ethPath: "M4 4h16v11h-4v4H8v-4H4zM8 4v4M12 4v4M16 4v4"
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

        NetGlyph {
            anchors.verticalCenter: parent.verticalCenter
            visible: st.showNet
            px: 18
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
                objectName: "statusVolumeLabel"
                anchors.verticalCenter: parent.verticalCenter
                text: st.showAudio ? (Audio.muted ? qsTr("Mute") : (Audio.percent + " %")) : ""
                color: (st.showAudio && Audio.muted) ? st.mutedInk : st.ink
                font.family: st.fontFamily
                font.pixelSize: st.labelPx
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
                renderType: Dock.unit === 1 ? Text.NativeRendering : Text.QtRendering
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
                renderType: Dock.unit === 1 ? Text.NativeRendering : Text.QtRendering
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
            NetGlyph {
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showNet
                px: 15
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
                font.pixelSize: Math.max(Dock.minText, st.labelPx - 1)
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
                renderType: Dock.unit === 1 ? Text.NativeRendering : Text.QtRendering
            }
        }
    }
}
