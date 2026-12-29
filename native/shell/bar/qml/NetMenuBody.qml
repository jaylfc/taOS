// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// Shared body of the network and Bluetooth menu, used by both taos-bar (NetMenu.qml) and taos-dock
// (QuickSettings.qml). Two pages, each with its switch at the top: "net" (Wi-Fi and Ethernet) and "bt".
Column {
    id: root
    objectName: "netMenuBody"
    property bool closing: false
    property string page: "net"
    property bool showBack: false      // quick settings has somewhere to go back to
    signal back()
    spacing: 8
    function clearSecrets() { wifi.clearSecrets() }
    onPageChanged: clearSecrets()

    readonly property bool bt: page === "bt"
    PanelHeader {
        title: root.bt ? qsTr("Bluetooth") : Wifi.switchVisible || Wifi.wifiExternal ? qsTr("Wi-Fi") : qsTr("Network")
        showBack: root.showBack || root.bt
        backName: root.showBack ? qsTr("Back to quick settings") : qsTr("Back to Wi-Fi")
        switchId: root.bt ? "pageSwitch-bluetooth" : "pageSwitch-wifi"
        switchName: root.bt ? qsTr("Bluetooth") : qsTr("Wi-Fi")
        switchShown: root.bt ? Bluetooth.switchVisible : Wifi.switchVisible
        switchEnabled: root.bt || Wifi.switchEnabled
        switchOn: root.bt ? Bluetooth.powered : Wifi.wifiEnabled
        onToggled: function (on) { root.bt ? Bluetooth.setPowered(on) : Wifi.setWifiEnabled(on) }
        onBack: {
            if (root.showBack) { root.back(); return }
            root.page = "net"
            root.forceActiveFocus()
        }
    }

    // A pairing question (code, PIN, permission) is asked on whichever page shows.
    BtRequestCard { width: parent.width }

    WifiNetworks { id: wifi; visible: !root.bt; closing: root.closing; onDismissed: root.forceActiveFocus() }
    EthernetPorts { visible: !root.bt }
    // The bar has one network icon: Bluetooth's page is one row away.
    MenuRow {
        id: toBt
        objectName: "bluetoothPage"
        visible: !root.bt && !root.showBack && (Bluetooth.switchVisible || Bluetooth.message.length > 0)
        title: qsTr("Bluetooth")
        subtitle: Bluetooth.message.length > 0 ? Bluetooth.message : Bluetooth.powered ? qsTr("On") : qsTr("Off")
        accessibleName: qsTr("Bluetooth, %1").arg(subtitle)
        accessibleHint: qsTr("Press Enter to open the Bluetooth page")
        chevron: true
        onActivated: { root.page = "bt"; root.forceActiveFocus() }
        BluetoothGlyph { anchors.centerIn: parent; color: toBt.glyphColor }
    }
    BluetoothDevices { visible: root.bt }

    // ---- Errors, in plain words ----
    ErrorNote {
        width: parent.width
        text: Bluetooth.errorText.length > 0 ? Bluetooth.errorText : Wifi.errorText
        onDismissed: { Wifi.clearError(); Bluetooth.clearError() }
    }
}
