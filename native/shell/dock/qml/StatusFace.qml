// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// Status island inside the dock's System zone: reuses the bar's NetworkIcon,
// VolumeIcon, BluetoothGlyph and BatteryIcon (no dots). Horizontal on bottom docks,
// compact stacked 2-row grid on side docks (like ClockFace.vertical).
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

    // Horizontal layout (bottom dock): network, volume icon, volume number (14 px semibold), Bluetooth, optional battery.
    // Unreadable marks are left out completely (never "--").
    Row {
        id: hRow
        objectName: st.vertical ? "statusHorizontalHidden" : "statusContent"
        visible: !st.vertical
        anchors.centerIn: parent
        spacing: 10

        Loader {
            anchors.verticalCenter: parent.verticalCenter
            visible: st.showNet
            active: !st.vertical && visible
            source: active ? "qrc:/taos/bar/qml/NetworkIcon.qml" : ""
            onLoaded: {
                item.kind = Qt.binding(function () { return Network.kind })
                item.strength = Qt.binding(function () { return Network.strength })
                item.color = Qt.binding(function () { return Network.kind === "offline" ? st.mutedInk : st.ink })
            }
        }

        Row {
            visible: st.showAudio
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            Loader {
                anchors.verticalCenter: parent.verticalCenter
                active: !st.vertical && parent.visible
                source: active ? "qrc:/taos/bar/qml/VolumeIcon.qml" : ""
                onLoaded: {
                    item.level = Qt.binding(function () { return Audio.level })
                    item.color = Qt.binding(function () { return Audio.muted ? st.mutedInk : st.ink })
                }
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

        Loader {
            anchors.verticalCenter: parent.verticalCenter
            visible: st.showBt
            active: !st.vertical && visible
            source: active ? "qrc:/taos/bar/qml/BluetoothGlyph.qml" : ""
            onLoaded: { item.color = Qt.binding(function () { return st.ink }) }
        }

        Row {
            visible: st.showBattery
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            Loader {
                anchors.verticalCenter: parent.verticalCenter
                active: !st.vertical && parent.visible
                source: active ? "qrc:/taos/bar/qml/BatteryIcon.qml" : ""
                onLoaded: {
                    item.percent = Qt.binding(function () { return Battery.percent })
                    item.charging = Qt.binding(function () { return Battery.charging })
                }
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

    // Stacked vertical layout (left/right side dock): fits inside small/medium/large cross width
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
            Loader {
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showNet
                active: st.vertical && visible
                source: active ? "qrc:/taos/bar/qml/NetworkIcon.qml" : ""
                onLoaded: {
                    item.kind = Qt.binding(function () { return Network.kind })
                    item.strength = Qt.binding(function () { return Network.strength })
                    item.color = Qt.binding(function () { return Network.kind === "offline" ? st.mutedInk : st.ink })
                }
            }
            Loader {
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showAudio
                active: st.vertical && visible
                source: active ? "qrc:/taos/bar/qml/VolumeIcon.qml" : ""
                onLoaded: {
                    item.level = Qt.binding(function () { return Audio.level })
                    item.color = Qt.binding(function () { return Audio.muted ? st.mutedInk : st.ink })
                }
            }
        }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 4
            Loader {
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showBt
                active: st.vertical && visible
                source: active ? "qrc:/taos/bar/qml/BluetoothGlyph.qml" : ""
                onLoaded: { item.color = Qt.binding(function () { return st.ink }) }
            }
            Loader {
                anchors.verticalCenter: parent.verticalCenter
                visible: st.showBattery
                active: st.vertical && visible
                source: active ? "qrc:/taos/bar/qml/BatteryIcon.qml" : ""
                onLoaded: {
                    item.percent = Qt.binding(function () { return Battery.percent })
                    item.charging = Qt.binding(function () { return Battery.charging })
                }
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
