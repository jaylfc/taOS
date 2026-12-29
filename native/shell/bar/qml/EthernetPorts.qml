// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The cable ports: one tile and one switch each. The tile and its switch are separate targets.
Column {
    id: root
    width: parent ? parent.width : 360
    spacing: 8

    SectionLabel { visible: Wifi.ethernetPorts.length > 0 || Network.ethernetPresent; text: qsTr("Ethernet") }
    Repeater {
        model: Wifi.ethernetPorts
        delegate: MenuRow {
            id: port
            required property var modelData
            objectName: "portRow-" + modelData.iface
            width: root.width
            title: modelData.title
            subtitle: modelData.text
            wrapSubtitle: true
            accessibleName: modelData.title + ", " + modelData.text
            interactive: false
            focusable: true
            emphasized: modelData.connected
            ticked: false
            DeviceGlyph { kind: "eth"; color: port.glyphColor; anchors.centerIn: parent }
            trailing: [
                MenuSwitch {
                    objectName: "portSwitch-" + port.modelData.iface
                    label: port.modelData.title
                    checked: port.modelData.on
                    onToggled: function (on) { Wifi.setPortEnabled(port.modelData.iface, on) }
                }
            ]
        }
    }
    // Without NetworkManager there is nothing to switch; the cable's state still shows.
    PanelNote {
        visible: Wifi.ethernetPorts.length === 0 && Network.ethernetPresent && Network.ethernetText.length > 0
        text: Network.ethernetText
    }
    // Turning off the only connection asks first.
    Column {
        visible: Wifi.ethernetConfirmPending
        width: parent.width
        spacing: 6
        Text {
            width: parent.width
            leftPadding: 4; rightPadding: 4
            wrapMode: Text.WordWrap
            text: Wifi.ethernetConfirmText
            color: Theme.text
            font.family: Theme.fontStack; font.pixelSize: Theme.fontSize - 1; font.weight: Font.DemiBold
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
        Row {
            x: 4; spacing: 8
            PillButton { objectName: "ethernetCancel"; text: qsTr("Cancel"); onActivated: Wifi.cancelEthernetOff() }
            PillButton { objectName: "ethernetConfirm"; text: qsTr("Turn off"); onActivated: Wifi.confirmEthernetOff() }
        }
    }
}
