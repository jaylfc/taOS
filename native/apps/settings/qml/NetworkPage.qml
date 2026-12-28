// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "network"
    readonly property var wifi: Settings.wifi
    readonly property var bt: Settings.bluetooth
    // Scanning and pairing run only while this page is on screen.
    readonly property bool shown: visible && Window.window && Window.window.visible
    onShownChanged: Settings.setNetworkActive(shown)
    Component.onCompleted: Settings.setNetworkActive(shown)
    Component.onDestruction: Settings.setNetworkActive(false)

    Note { tone: "danger"; text: page.wifi.errorText }
    // the connection now, and the cable under it
    SettingGroup {
        SettingRow {
            settingId: "network.status"
            glyph: page.wifi.kind === "wired" ? "cable" : page.wifi.kind === "wifi" ? "wifi" : "wifi-off"
            tileColor: page.wifi.kind === "wifi" || page.wifi.kind === "wired" ? Look.fillHue("green") : Look.avatarOffline
            description: !page.wifi.available ? qsTr("NetworkManager is not running, so only what is known is shown.")
                       : page.wifi.kind === "wifi" ? qsTr("Connected to %1").arg(page.wifi.activeSsid)
                       : page.wifi.kind === "wired" ? qsTr("Connected by cable") : qsTr("Not connected")
            BodyText { text: page.wifi.ethernetPresent ? page.wifi.ethernetText : ""; color: Look.textSecondary; wrapMode: Text.NoWrap; visible: text.length > 0 }
        }
        SettingRow {
            visible: page.wifi.ethernetPresent || page.wifi.ethernetSwitchVisible
            settingId: "network.ethernet"
            glyph: "cable"
            note: page.wifi.ethernetMessage.length > 0 ? page.wifi.ethernetMessage : page.wifi.ethernetText
            TaosSwitch {
                id: ethToggle
                visible: page.wifi.ethernetSwitchVisible
                enabled: page.wifi.ethernetSwitchEnabled
                label: qsTr("Ethernet")
                checked: page.wifi.ethernetEnabled
                onFlipped: (on) => { ethToggle.checked = page.wifi.ethernetEnabled; page.wifi.setEthernetEnabled(on) }
                Binding { target: ethToggle; property: "checked"; value: page.wifi.ethernetEnabled }
            }
        }
        SettingRow {
            visible: page.wifi.ethernetUnmanaged
            title: qsTr("Cable management")
            note: page.wifi.ethernetActionResult
            PillButton {
                big: true
                enabled: !page.wifi.ethernetTakingOver
                text: page.wifi.ethernetTakingOver ? qsTr("Asking for permission") : qsTr("Let taOS manage it")
                onClicked: page.wifi.takeOverEthernet()
            }
        }
        Item {
            width: parent.width
            visible: page.wifi.ethernetConfirmPending
            height: visible ? ethConfirmCol.implicitHeight + 24 : 0
            Accessible.role: Accessible.AlertMessage
            Accessible.name: page.wifi.ethernetConfirmText
            Rectangle { x: 18; width: parent.width - 36; height: 1; color: Look.hairline }
            ColumnLayout {
                id: ethConfirmCol
                x: 18; y: 12; width: parent.width - 36
                spacing: 8
                BodyText { Layout.fillWidth: true; text: page.wifi.ethernetConfirmText; font.weight: Font.DemiBold; Accessible.ignored: true }
                RowLayout {
                    spacing: 8
                    PillButton { big: true; text: qsTr("Cancel"); onClicked: page.wifi.cancelEthernetOff() }
                    PillButton { big: true; variant: "primary"; text: qsTr("Turn off"); onClicked: page.wifi.confirmEthernetOff() }
                }
            }
        }
    }

    Column {
        width: parent.width
        spacing: 8
        visible: page.wifi.switchVisible
        SettingRow {
            flat: true
            settingId: "network.wifi"
            note: page.wifi.wifiMessage
            TaosSwitch {
                id: wifiToggle
                label: qsTr("Wi-Fi")
                enabled: page.wifi.switchEnabled
                checked: page.wifi.wifiEnabled
                onFlipped: (on) => { wifiToggle.checked = page.wifi.wifiEnabled; page.wifi.setWifiEnabled(on) }
                Binding { target: wifiToggle; property: "checked"; value: page.wifi.wifiEnabled }
            }
        }
        SettingGroup {
            Repeater {
                model: page.wifi.wifiEnabled && page.wifi.switchEnabled ? page.wifi.networks : null
                delegate: WifiRow {
                    wifi: page.wifi
                    pageShown: page.shown
                }
            }
        }
    }
    Note { visible: !page.wifi.switchVisible && page.wifi.wifiMessage.length > 0; text: page.wifi.wifiMessage }

    Note { tone: "danger"; text: page.bt.errorText }
    Column {
        width: parent.width
        spacing: 8
        visible: page.bt.switchVisible
        SettingRow {
            flat: true
            settingId: "network.bluetooth"
            note: page.bt.message
            TaosSwitch { label: qsTr("Bluetooth"); checked: page.bt.powered; onFlipped: (on) => page.bt.setPowered(on) }
        }
        SettingGroup {
            // A pairing question from the device: confirm a code, or type one.
            Item {
                id: request
                width: parent.width
                visible: page.bt.requestKind !== 0
                height: visible ? reqCol.implicitHeight + 28 : 0
                Accessible.role: Accessible.AlertMessage
                Accessible.name: qsTr("Pairing with %1. Code %2").arg(page.bt.requestDevice).arg(page.bt.requestCode)
                ColumnLayout {
                    id: reqCol
                    x: 18; y: 14; width: parent.width - 36
                    spacing: 8
                    BodyText { Layout.fillWidth: true; text: qsTr("Pairing with %1").arg(page.bt.requestDevice); font.weight: Font.DemiBold; Accessible.ignored: true }
                    BodyText {
                        Layout.fillWidth: true
                        visible: page.bt.requestCode.length > 0
                        text: page.bt.requestKind === 4 || page.bt.requestKind === 5 ? qsTr("Type the code the device shows.") : qsTr("Code: %1").arg(page.bt.requestCode)
                        color: Look.textSecondary
                    }
                    RowLayout {
                        spacing: 8
                        TaosField {
                            id: code
                            pill: true
                            visible: page.bt.requestKind === 4 || page.bt.requestKind === 5
                            Layout.preferredWidth: 140
                            Layout.preferredHeight: 36
                            accessibleName: qsTr("Pairing code")
                        }
                        PillButton { big: true; text: qsTr("Cancel"); onClicked: page.bt.respond(false, "") }
                        PillButton { big: true; variant: "primary"; text: qsTr("Pair"); onClicked: page.bt.respond(true, code.text) }
                    }
                }
            }
            Repeater {
                model: page.bt.powered ? page.bt.paired : null
                delegate: SettingRow {
                    required property string path
                    required property string name
                    required property string icon
                    required property bool connected
                    required property bool busy
                    required property string description
                    readonly property bool hearable: icon.indexOf("audio") === 0
                    title: name
                    note: description
                    glyph: hearable ? "headphones" : icon.indexOf("mouse") >= 0 ? "mouse" : "bluetooth"
                    glyphColor: connected ? Look.accent : Look.text
                    PillButton { big: true; text: qsTr("Forget"); onClicked: page.bt.forget(path) }
                    PillButton {
                        big: true
                        enabled: !busy
                        text: connected ? qsTr("Disconnect") : qsTr("Connect")
                        onClicked: connected ? page.bt.disconnectDevice(path) : page.bt.connectDevice(path)
                    }
                }
            }
        }
    }
    // Plugins' own panels for this page (declarative: drawn here in Settings' style).
    Repeater {
        model: Settings.plugins.revision >= 0 ? Settings.plugins.settingsFaces("network") : []
        delegate: PluginPanel { required property var modelData; face: modelData; active: page.shown }
    }
    SettingGroup {
        heading: qsTr("Nearby devices")
        visible: page.bt.switchVisible && page.bt.powered && page.bt.nearbyCount > 0
        Repeater {
            model: page.bt.powered ? page.bt.nearby : null
            delegate: SettingRow {
                required property string path
                required property string name
                required property bool busy
                required property string description
                title: name
                note: description
                glyph: "bluetooth"
                PillButton { big: true; enabled: !busy; text: busy ? qsTr("Pairing...") : qsTr("Pair"); onClicked: page.bt.pair(path) }
            }
        }
    }
    Note {
        visible: !page.bt.switchVisible
        text: page.bt.available ? qsTr("This device has no Bluetooth.") : qsTr("Bluetooth settings need BlueZ, which is not running.")
    }
}
