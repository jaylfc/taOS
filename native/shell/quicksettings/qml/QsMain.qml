// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQml.Models
import Taos.QuickSettings
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

// The first page of quick settings: up to four tiles, the two thick sliders, the buttons and the bottom line.
// Hardware that is not there has no tile. While locked, no network, device or person is named.
Column {
    id: main
    spacing: 9
    signal openPage(string page)

    readonly property bool locked: Session.locked
    readonly property var ports: Wifi.ethernetPorts
    readonly property int connectedPorts: ports.filter(function (p) { return p.connected }).length
    readonly property bool hasWifi: Wifi.switchVisible || Wifi.wifiExternal
    readonly property bool hasEthernet: ports.length > 0
    readonly property bool hasBluetooth: Bluetooth.switchVisible
    readonly property bool hasSound: Audio.available
    readonly property var present: [hasWifi, hasEthernet, hasBluetooth, hasSound]
    // Two by two; a tile left over at the end takes the whole row.
    function tileWidth(i) {
        var count = present.filter(function (p) { return p }).length
        return count % 2 === 1 && present.lastIndexOf(true) === i ? width : (width - 8) / 2
    }

    property string headset: ""
    property string outputName: ""
    function readHeadset() {
        var found = ""
        for (var i = 0; i < devices.count && !found; ++i) {
            var d = devices.objectAt(i)
            if (d && d.connected) found = d.name
        }
        headset = found
    }
    function readOutput() {
        var found = ""
        for (var i = 0; i < sinks.count && !found; ++i) {
            var d = sinks.objectAt(i)
            if (d && d.active) found = d.label
        }
        outputName = found
    }
    Instantiator {
        id: devices
        model: Bluetooth.paired
        delegate: QtObject {
            required property string name
            required property bool connected
            onNameChanged: main.readHeadset()
            onConnectedChanged: main.readHeadset()
        }
        onObjectAdded: main.readHeadset()
        onObjectRemoved: Qt.callLater(main.readHeadset)
    }
    Instantiator {
        id: sinks
        model: Audio.outputs
        delegate: QtObject {
            required property string label
            required property bool active
            onLabelChanged: main.readOutput()
            onActiveChanged: main.readOutput()
        }
        onObjectAdded: main.readOutput()
        onObjectRemoved: Qt.callLater(main.readOutput)
    }

    Flow {
        width: parent.width
        spacing: 8

        QsTile {
            objectName: "tile-wifi"
            visible: main.hasWifi
            width: main.tileWidth(0)
            title: qsTr("Wi-Fi")
            glyph: "wifi"
            toggles: !Wifi.wifiExternal && Wifi.switchEnabled
            active: Wifi.wifiExternal ? Wifi.activeSsid.length > 0 : Wifi.wifiEnabled
            subtitle: main.locked ? (active ? qsTr("On") : qsTr("Off"))
                    : Wifi.wifiExternal ? Wifi.wifiMessage
                    : !Wifi.switchEnabled ? qsTr("Switched off")
                    : !Wifi.wifiEnabled ? qsTr("Off")
                    : Wifi.activeSsid.length > 0 ? Wifi.activeSsid : qsTr("On")
            canOpen: !main.locked
            onToggled: Wifi.setWifiEnabled(!Wifi.wifiEnabled)
            onOpened: main.openPage("net")
        }
        QsTile {
            objectName: "tile-ethernet"
            visible: main.hasEthernet
            width: main.tileWidth(1)
            readonly property var only: main.ports.length === 1 ? main.ports[0] : null
            title: qsTr("Ethernet")
            glyph: "eth"
            toggles: only !== null
            checked: only !== null && only.on
            active: main.connectedPorts > 0
            subtitle: only !== null ? (only.connected ? qsTr("Connected") : only.text)
                    : qsTr("%1 of %2 ports").arg(main.connectedPorts).arg(main.ports.length)
            spoken: only !== null ? subtitle : qsTr("%1 of %2 ports connected").arg(main.connectedPorts).arg(main.ports.length)
            wraps: true
            canOpen: !main.locked
            onToggled: Wifi.setPortEnabled(only.iface, !only.on)
            onOpened: main.openPage("net")
        }
        QsTile {
            objectName: "tile-bluetooth"
            visible: main.hasBluetooth
            width: main.tileWidth(2)
            title: qsTr("Bluetooth")
            glyph: "bt"
            active: Bluetooth.powered
            subtitle: !Bluetooth.powered ? qsTr("Off") : (!main.locked && main.headset.length > 0 ? main.headset : qsTr("On"))
            canOpen: !main.locked
            onToggled: Bluetooth.setPowered(!Bluetooth.powered)
            onOpened: main.openPage("bt")
        }
        QsTile {
            objectName: "tile-sound"
            visible: main.hasSound
            width: main.tileWidth(3)
            title: qsTr("Sound")
            glyph: Audio.muted ? "mute" : "snd"
            toggles: Audio.hasOutput
            active: Audio.hasOutput && !Audio.muted
            subtitle: !Audio.hasOutput ? qsTr("No output") : Audio.muted ? qsTr("Muted")
                    : !main.locked && main.outputName.length > 0 ? main.outputName : qsTr("On")
            canOpen: !main.locked
            onToggled: Audio.toggleMute()
            onOpened: main.openPage("audio")
        }
    }

    // Turning off the only connection asks first.
    Column {
        visible: Wifi.ethernetConfirmPending
        width: parent.width
        spacing: 6
        Text {
            width: parent.width; wrapMode: Text.WordWrap
            text: Wifi.ethernetConfirmText; textFormat: Text.PlainText; color: Theme.text
            font.family: Theme.fontStack; font.pixelSize: Theme.fontSize; font.weight: Font.DemiBold
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
        Row {
            spacing: 8
            BarQml.PillButton { objectName: "ethernetCancel"; text: qsTr("Cancel"); onActivated: Wifi.cancelEthernetOff() }
            BarQml.PillButton { objectName: "ethernetConfirm"; text: qsTr("Turn off"); onActivated: Wifi.confirmEthernetOff() }
        }
    }

    BarQml.ThickSlider {
        id: light
        objectName: "brightness-slider"
        visible: Brightness.available
        width: parent.width
        label: qsTr("Brightness")
        minimum: 5
        value: Brightness.percent
        onMoved: function (v) { Brightness.setPercent(v) }
        QsGlyph { name: "sun"; color: light.iconColor }
    }
    BarQml.ThickSlider {
        id: volume
        objectName: "volume-slider"
        visible: Audio.hasOutput
        width: parent.width
        label: qsTr("Output volume")
        value: Audio.percent
        dimmed: Audio.muted
        valueText: Audio.muted ? qsTr("Muted") : qsTr("%1 %").arg(Math.round(shown))
        onMoved: function (v) { Audio.setPercent(v) }
        QsGlyph { name: Audio.muted ? "mute" : "snd"; color: volume.iconColor }
    }
    Text {
        width: parent.width; wrapMode: Text.WordWrap
        visible: text.length > 0
        text: Brightness.errorText.length > 0 ? Brightness.errorText : Notify.errorText
        textFormat: Text.PlainText; color: Theme.danger
        font.family: Theme.fontStack; font.pixelSize: Theme.fontSize - 1
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }

    Flow {
        width: parent.width
        spacing: 8
        QsAction {
            objectName: "action-quiet"
            label: qsTr("Quiet"); glyph: "bell"
            Accessible.description: qsTr("Do Not Disturb")
            checkable: true; on: Notify.dnd
            onClicked: Notify.set("dnd", !Notify.dnd)
        }
        QsAction {
            objectName: "action-dark"
            label: qsTr("Dark"); glyph: "moon"
            checkable: true; on: Theme.variant !== "light"
            onClicked: Themes.setMode(on ? "light" : "dark")
        }
        QsAction {
            objectName: "action-screenshot"
            visible: Session.hasScreenshot && !main.locked   // a screenshot hangs on a locked session
            label: qsTr("Screenshot"); glyph: "shot"
            onClicked: { Host.closeMenu(); Host.runCommand("spectacle", []) }
        }
        QsAction {
            objectName: "action-display"
            visible: !main.locked && (Bar.Display.outputs.length > 0 || Session.hasSettings)
            label: qsTr("Display"); glyph: "mon"
            onClicked: {
                if (Bar.Display.outputs.length > 0) main.openPage("display")
                else { Host.closeMenu(); Host.runCommand("taos-settings", ["--section", "display"]) }
            }
        }
    }

    QsFoot { width: parent.width }
}
