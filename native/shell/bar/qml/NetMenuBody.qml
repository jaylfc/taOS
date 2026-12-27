// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// Shared body of the network and Bluetooth menu, used by both taos-bar (NetMenu.qml)
// and taos-dock (QuickSettings.qml) so nothing is written twice.
Column {
    id: root
    objectName: "netMenuBody"
    property bool closing: false
    readonly property string fontFamily: Theme.fontStack
    spacing: 2
    function clearSecrets() { if (typeof hidPass !== 'undefined') hidPass.clear() }

    // ---- Bluetooth request (pairing code, PIN, permission) ----
    BtRequestCard { width: parent.width }

    // ---- Wi-Fi ----
    Item {
        width: parent.width
        height: 32
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Wi-Fi")
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.Bold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        MenuSwitch {
            visible: Wifi.switchVisible
            enabled: Wifi.switchEnabled
            anchors.right: parent.right; anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            label: qsTr("Wi-Fi")
            checked: Wifi.wifiEnabled
            onToggled: function (on) { Wifi.setWifiEnabled(on) }
        }
    }
    Text {
        visible: Wifi.wifiMessage.length > 0
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 6
        wrapMode: Text.WordWrap
        text: Wifi.wifiMessage
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Repeater {
        model: Wifi.wifiMessage.length === 0 ? Wifi.networks : null
        delegate: Column {
            id: wd
            required property string ssid
            required property int strength
            required property bool secured
            required property bool active
            required property bool known
            required property bool connecting
            required property bool supported
            required property string description
            width: root.width
            MenuRow {
                title: wd.ssid
                accessibleName: wd.description
                accessibleHint: wd.known || wd.active ? qsTr("Press Delete to %1").arg(wd.active ? qsTr("disconnect") : qsTr("forget")) : ""
                emphasized: wd.active
                actionText: wd.active ? qsTr("Disconnect") : wd.known ? qsTr("Forget") : ""
                onActivated: Wifi.connectTo(wd.ssid)
                onActionTriggered: wd.active ? Wifi.disconnectWifi() : Wifi.forget(wd.ssid)
                SignalGlyph { strength: wd.strength; anchors.verticalCenter: parent.verticalCenter; anchors.horizontalCenter: parent.horizontalCenter }
                trailing: [
                    Row {
                        spacing: 6
                        anchors.verticalCenter: parent.verticalCenter
                        Spinner { visible: wd.connecting; running: wd.connecting; anchors.verticalCenter: parent.verticalCenter }
                        LockGlyph { visible: wd.secured && !wd.active; anchors.verticalCenter: parent.verticalCenter }
                        CheckGlyph { visible: wd.active && !wd.connecting; anchors.verticalCenter: parent.verticalCenter }
                    }
                ]
            }
            Item {
                id: pwBox
                visible: Wifi.passwordSsid === wd.ssid
                width: parent.width
                height: visible ? 42 : 0
                onVisibleChanged: { pw.clear(); if (visible) { Qt.callLater(function () { pw.focusInput() }); if (Wifi.passwordRetry) pw.fail() } }
                Connections { target: root; function onClosingChanged() { pw.clear() } }
                PillField {
                    id: pw
                    anchors.left: parent.left; anchors.right: parent.right
                    anchors.leftMargin: 8; anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    secret: true
                    placeholder: qsTr("Password for %1").arg(wd.ssid)
                    onSubmitted: function (t) { var s = wd.ssid; pw.clear(); Wifi.submitPassword(s, t) }
                    onEscaped: { pw.clear(); Wifi.cancelPassword(); root.forceActiveFocus() }
                }
            }
        }
    }
    MenuRow {
        id: hiddenRow
        property bool expanded: false
        visible: Wifi.wifiMessage.length === 0
        height: visible ? 34 : 0
        title: qsTr("Other network…")
        accessibleName: qsTr("Join a hidden network")
        onActivated: { expanded = !expanded; if (expanded) Qt.callLater(function () { hidName.focusInput() }) }
        Text {
            anchors.centerIn: parent
            text: "+"
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 17; font.weight: Font.Light
        }
    }
    Column {
        visible: hiddenRow.expanded && Wifi.wifiMessage.length === 0
        width: parent.width
        spacing: 6
        topPadding: 2; bottomPadding: 6
        onVisibleChanged: if (!visible) hidPass.clear()
        PillField {
            id: hidName
            x: 8; width: parent.width - 16
            placeholder: qsTr("Network name")
            actionName: qsTr("Next")
            onSubmitted: hidPass.focusInput()
            onEscaped: { hidPass.clear(); hiddenRow.expanded = false; root.forceActiveFocus() }
        }
        PillField {
            id: hidPass
            x: 8; width: parent.width - 16
            secret: true
            allowEmpty: true
            actionName: qsTr("Join")
            placeholder: qsTr("Password, if it has one")
            onSubmitted: function (t) { if (hidName.text.length === 0) { hidName.focusInput(); return } Wifi.connectHidden(hidName.text, t); hidName.clear(); hidPass.clear(); hiddenRow.expanded = false }
            onEscaped: { hidPass.clear(); hiddenRow.expanded = false; root.forceActiveFocus() }
        }
    }

    Rectangle { width: parent.width; height: 1; color: Theme.stroke; opacity: 0.8 }

    // ---- Ethernet ----
    Item {
        visible: Network.ethernetPresent || Wifi.ethernetSwitchVisible
        width: parent.width
        height: visible ? 32 : 0
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Ethernet")
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.Bold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        MenuSwitch {
            visible: Wifi.ethernetSwitchVisible
            enabled: Wifi.ethernetSwitchEnabled
            anchors.right: parent.right; anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            label: qsTr("Ethernet")
            checked: Wifi.ethernetEnabled
            onToggled: function (on) { Wifi.setEthernetEnabled(on) }
        }
    }
    Text {
        visible: (Network.ethernetPresent || Wifi.ethernetSwitchVisible) && Network.ethernetText.length > 0
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 4
        wrapMode: Text.WordWrap
        text: Network.ethernetText
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Ethernet, %1").arg(text)
    }
    Text {
        visible: Wifi.ethernetMessage.length > 0
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 4
        wrapMode: Text.WordWrap
        text: Wifi.ethernetMessage
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Item {
        visible: Wifi.ethernetUnmanaged
        width: parent.width
        height: visible ? 34 : 0
        PillButton {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            enabled: !Wifi.ethernetTakingOver
            text: Wifi.ethernetTakingOver ? qsTr("Asking for permission") : qsTr("Let taOS manage it")
            onActivated: Wifi.takeOverEthernet()
        }
    }
    Text {
        visible: Wifi.ethernetActionResult.length > 0
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 4
        wrapMode: Text.WordWrap
        text: Wifi.ethernetActionResult
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Column {
        visible: Wifi.ethernetConfirmPending
        width: parent.width
        spacing: 6
        topPadding: 2; bottomPadding: 6
        Text {
            width: parent.width
            leftPadding: 10; rightPadding: 10
            wrapMode: Text.WordWrap
            text: Wifi.ethernetConfirmText
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 12
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
        Row {
            x: 10
            spacing: 8
            PillButton { text: qsTr("Cancel"); onActivated: Wifi.cancelEthernetOff() }
            PillButton { text: qsTr("Turn off"); onActivated: Wifi.confirmEthernetOff() }
        }
    }
    Rectangle { visible: Network.ethernetPresent || Wifi.ethernetSwitchVisible; width: parent.width; height: 1; color: Theme.stroke; opacity: 0.8 }

    // ---- Bluetooth ----
    Item {
        width: parent.width
        height: 32
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Bluetooth")
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.Bold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        MenuSwitch {
            visible: Bluetooth.switchVisible
            anchors.right: parent.right; anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            label: qsTr("Bluetooth")
            checked: Bluetooth.powered
            onToggled: function (on) { Bluetooth.setPowered(on) }
        }
    }
    Text {
        visible: Bluetooth.message.length > 0
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 6
        wrapMode: Text.WordWrap
        text: Bluetooth.message
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Repeater {
        model: Bluetooth.message.length === 0 ? Bluetooth.paired : null
        delegate: MenuRow {
            id: pd
            required property string path
            required property string name
            required property bool connected
            required property bool busy
            required property int battery
            required property string description
            title: pd.name
            subtitle: (pd.busy ? qsTr("Working…") : pd.connected ? qsTr("Connected") : qsTr("Not connected"))
                      + (pd.battery >= 0 ? "  ·  " + pd.battery + "%" : "")
            accessibleName: pd.description
            accessibleHint: qsTr("Press Enter to %1, Delete to forget").arg(pd.connected ? qsTr("disconnect") : qsTr("connect"))
            actionText: qsTr("Forget")
            onActivated: if (!pd.busy) { pd.connected ? Bluetooth.disconnectDevice(pd.path) : Bluetooth.connectDevice(pd.path) }
            onActionTriggered: Bluetooth.forget(pd.path)
            BluetoothGlyph { anchors.centerIn: parent; color: pd.connected ? Theme.accent : Theme.textSecondary }
            trailing: [ Spinner { visible: pd.busy; running: pd.busy } ]
        }
    }
    Text {
        visible: Bluetooth.message.length === 0 && Bluetooth.pairedCount === 0
        width: parent.width
        leftPadding: 10; bottomPadding: 4
        text: qsTr("No paired devices")
        color: Theme.textTertiary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Item {
        visible: Bluetooth.message.length === 0 && (Bluetooth.discovering || Bluetooth.nearbyCount > 0)
        width: parent.width
        height: visible ? 28 : 0
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Nearby")
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
            Accessible.name: Bluetooth.discovering ? qsTr("Nearby, looking for devices") : qsTr("Nearby")
        }
        Spinner { visible: Bluetooth.discovering; running: Bluetooth.discovering; anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter }
    }
    Repeater {
        model: Bluetooth.message.length === 0 ? Bluetooth.nearby : null
        delegate: MenuRow {
            id: nd
            required property string path
            required property string name
            required property bool busy
            required property string description
            title: nd.name
            subtitle: nd.busy ? qsTr("Pairing…") : qsTr("Not paired")
            accessibleName: nd.description
            accessibleHint: qsTr("Press Enter to pair")
            actionText: qsTr("Pair")
            actionAlways: true
            onActivated: if (!nd.busy) Bluetooth.pair(nd.path)
            onActionTriggered: if (!nd.busy) Bluetooth.pair(nd.path)
            BluetoothGlyph { anchors.centerIn: parent; color: Theme.textTertiary }
            trailing: [ Spinner { visible: nd.busy; running: nd.busy } ]
        }
    }

    // ---- Errors, in plain words ----
    ErrorNote {
        width: parent.width
        text: Bluetooth.errorText.length > 0 ? Bluetooth.errorText : Wifi.errorText
        onDismissed: { Wifi.clearError(); Bluetooth.clearError() }
    }
    Item { width: 1; height: 2 }
}
