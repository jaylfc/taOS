// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// Status island inside the dock's System zone: reuses the bar's NetworkIcon,
// VolumeIcon, BluetoothGlyph and BatteryIcon (no dots). Clicking opens QuickSettings.qml.
Item {
    id: st
    readonly property string fontFamily: Theme.fontStack
    readonly property color ink: Theme.text
    readonly property color mutedInk: Theme.textSecondary
    readonly property bool hasNet: typeof Network !== "undefined" && Network !== null
    readonly property bool hasAudio: typeof Audio !== "undefined" && Audio !== null
    readonly property bool hasBt: typeof Bluetooth !== "undefined" && Bluetooth !== null
    readonly property bool hasBattery: typeof Battery !== "undefined" && Battery !== null

    Row {
        anchors.centerIn: parent
        spacing: 6

        // Network icon (Wi-Fi / Ethernet / Offline) from taos-bar
        Loader {
            id: netIcon
            anchors.verticalCenter: parent.verticalCenter
            active: st.hasNet
            source: active ? "qrc:/taos/bar/qml/NetworkIcon.qml" : ""
            onLoaded: {
                item.kind = Qt.binding(function () { return Network.kind })
                item.strength = Qt.binding(function () { return Network.strength })
                item.color = Qt.binding(function () { return Network.kind === "offline" ? st.mutedInk : st.ink })
            }
        }

        // Volume icon + numeric percentage
        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Loader {
                id: volIcon
                anchors.verticalCenter: parent.verticalCenter
                active: st.hasAudio
                source: active ? "qrc:/taos/bar/qml/VolumeIcon.qml" : ""
                onLoaded: {
                    item.level = Qt.binding(function () { return Audio.level })
                    item.color = Qt.binding(function () { return Audio.muted ? st.mutedInk : st.ink })
                }
            }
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
        }

        // Bluetooth icon when adapter is available and powered
        Loader {
            id: btIcon
            anchors.verticalCenter: parent.verticalCenter
            visible: st.hasBt && Bluetooth.available && Bluetooth.powered
            active: visible
            source: active ? "qrc:/taos/bar/qml/BluetoothGlyph.qml" : ""
            onLoaded: {
                item.color = Qt.binding(function () { return st.ink })
            }
        }

        // Battery icon + percentage (only when a battery is present)
        Row {
            visible: st.hasBattery && Battery.present
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Loader {
                anchors.verticalCenter: parent.verticalCenter
                active: parent.visible
                source: active ? "qrc:/taos/bar/qml/BatteryIcon.qml" : ""
                onLoaded: {
                    item.percent = Qt.binding(function () { return Battery.percent })
                    item.charging = Qt.binding(function () { return Battery.charging })
                    item.color = Qt.binding(function () {
                        return (Battery.percent <= 20 && !Battery.charging) ? Theme.danger : st.mutedInk
                    })
                }
            }
            Text {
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
}
