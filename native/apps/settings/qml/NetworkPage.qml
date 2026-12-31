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
    question: request.visible ? request : null
    onShownChanged: Settings.setNetworkActive(shown)
    Component.onCompleted: Settings.setNetworkActive(shown)
    Component.onDestruction: Settings.setNetworkActive(false)

    Note { tone: "danger"; text: page.wifi.errorText }
    // The cable ports. A row for each says how it stands, so the connection has a row of its own only when no row
    // can say it: nothing is connected at all, or the network settings cannot be reached.
    SettingGroup {
        id: cables
        readonly property bool unsaid: !page.wifi.available || (page.wifi.kind !== "wifi" && page.wifi.kind !== "wired")
        settingId: "network.status"
        visible: unsaid || page.wifi.ethernetPorts.length > 0 || page.wifi.ethernetPresent
        SettingRow {
            visible: cables.unsaid
            settingId: "network.status"
            linkable: false
            glyph: "wifi-off"
            tileColor: Look.avatarOffline
            description: !page.wifi.available ? qsTr("Network settings are not available right now, so only what is known is shown.")
                                              : qsTr("Not connected")
        }
        // one row and one switch per cable port
        Repeater {
            model: page.wifi.ethernetPorts
            delegate: SettingRow {
                id: portRow
                required property var modelData
                required property int index
                settingId: "network.ethernet"
                linkable: index === 0
                title: modelData.title
                note: modelData.text
                glyph: "cable"
                tileColor: modelData.connected ? Look.fillHue("green") : Look.avatarOffline
                TaosSwitch {
                    id: portToggle
                    objectName: "portSwitch-" + portRow.modelData.iface
                    label: portRow.modelData.title
                    checked: portRow.modelData.on
                    onFlipped: (on) => { portToggle.checked = portRow.modelData.on; page.wifi.setPortEnabled(portRow.modelData.iface, on) }
                    Binding { target: portToggle; property: "checked"; value: portRow.modelData.on }
                }
            }
        }
        SettingRow {
            visible: page.wifi.ethernetPorts.length === 0 && page.wifi.ethernetPresent
            settingId: "network.ethernet"
            glyph: "cable"
            note: page.wifi.ethernetText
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
        visible: page.wifi.switchVisible || page.wifi.wifiExternal
        SettingRow {
            flat: true
            settingId: "network.wifi"
            note: page.wifi.wifiMessage
            TaosSwitch {
                id: wifiToggle
                label: qsTr("Wi-Fi")
                visible: page.wifi.switchVisible
                enabled: page.wifi.switchEnabled
                checked: page.wifi.wifiEnabled
                onFlipped: (on) => { wifiToggle.checked = page.wifi.wifiEnabled; page.wifi.setWifiEnabled(on) }
                Binding { target: wifiToggle; property: "checked"; value: page.wifi.wifiEnabled }
            }
        }
        SettingGroup {
            visible: page.wifi.switchVisible
            Repeater {
                model: page.wifi.wifiEnabled && page.wifi.switchEnabled ? page.wifi.networks : null
                delegate: WifiRow {
                    wifi: page.wifi
                    pageShown: page.shown
                }
            }
        }
    }
    Note { visible: !page.wifi.switchVisible && !page.wifi.wifiExternal && page.wifi.wifiMessage.length > 0; text: page.wifi.wifiMessage }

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
                    required property string detail
                    readonly property bool hearable: icon.indexOf("audio") === 0
                    title: name
                    note: detail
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
                required property string detail
                title: name
                note: detail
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
