// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// Compact status cluster inside the dock's System zone: network state, volume %,
// Bluetooth indicator, and battery % when present. Clicking opens QuickSettings.qml.
Item {
    id: st
    readonly property string fontFamily: Theme.fontStack
    readonly property color ink: Theme.text
    readonly property color mutedInk: Theme.textSecondary

    readonly property bool hasNet: typeof Network !== "undefined" && Network !== null
    readonly property bool hasAudio: typeof Audio !== "undefined" && Audio !== null
    readonly property bool hasBattery: typeof Battery !== "undefined" && Battery !== null

    Row {
        anchors.centerIn: parent
        spacing: 6

        // Network indicator dot + short glyph
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: 8; height: 8; radius: 4
            color: (!st.hasNet || Network.kind === "offline") ? st.mutedInk : Theme.accent
        }

        // Volume readout
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: (!st.hasAudio || !Audio.hasOutput) ? "--" : (Audio.muted ? qsTr("Mute") : (Audio.percent + "%"))
            color: (st.hasAudio && Audio.muted) ? st.mutedInk : st.ink
            font.family: st.fontFamily
            font.pixelSize: Math.max(10, Math.round(Theme.fontSize * 0.85))
            font.weight: Font.Medium
            font.features: { "tnum": 1 }
            renderType: Text.NativeRendering
        }

        // Battery readout (only when a battery is present)
        Text {
            visible: st.hasBattery && Battery.present
            anchors.verticalCenter: parent.verticalCenter
            text: st.hasBattery ? (Battery.percent + "%") : ""
            color: (st.hasBattery && Battery.percent <= 20 && !Battery.charging) ? Theme.danger : st.mutedInk
            font.family: st.fontFamily
            font.pixelSize: Math.max(10, Math.round(Theme.fontSize * 0.85))
            font.weight: Font.Medium
            font.features: { "tnum": 1 }
            renderType: Text.NativeRendering
        }
    }
}
