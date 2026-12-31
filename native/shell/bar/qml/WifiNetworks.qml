// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The Wi-Fi page: the networks as tiles, the password field under the one that asks, and a hidden network.
// No password is kept: every way of leaving a field empties it.
Column {
    id: root
    property bool closing: false
    signal dismissed()              // Escape in a field: the menu takes the keyboard back
    width: parent ? parent.width : 360
    spacing: 8
    function clearSecrets() { hidPass.clear(); Wifi.cancelPassword() }   // the field of a network goes, and with it what was typed
    onVisibleChanged: if (!visible) { hidPass.clear(); hiddenRow.expanded = false }

    PanelNote { visible: Wifi.wifiMessage.length > 0; text: Wifi.wifiMessage }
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
            spacing: 6
            MenuRow {
                id: net
                objectName: "wifiRow"
                title: wd.ssid
                subtitle: wd.connecting ? qsTr("Connecting…") : wd.active ? qsTr("Connected") : wd.known ? qsTr("Saved")
                          : wd.secured ? qsTr("Secured") : qsTr("Open")
                accessibleName: wd.description
                accessibleHint: wd.known || wd.active ? qsTr("Press Delete to %1").arg(wd.active ? qsTr("disconnect") : qsTr("forget")) : ""
                emphasized: wd.active
                ticked: !wd.connecting
                actionText: wd.active ? qsTr("Disconnect") : wd.known ? qsTr("Forget") : ""
                onActivated: Wifi.connectTo(wd.ssid)
                onActionTriggered: wd.active ? Wifi.disconnectWifi() : Wifi.forget(wd.ssid)
                SignalGlyph { strength: wd.strength; color: net.glyphColor; anchors.centerIn: parent }
                trailing: [
                    Row {
                        spacing: 6
                        Spinner { visible: wd.connecting; running: wd.connecting; anchors.verticalCenter: parent.verticalCenter }
                        LockGlyph { visible: wd.secured && !wd.active; anchors.verticalCenter: parent.verticalCenter }
                    }
                ]
            }
            PillField {
                id: pw
                visible: Wifi.passwordSsid === wd.ssid
                width: parent.width
                secret: true
                placeholder: qsTr("Password for %1").arg(wd.ssid)
                onVisibleChanged: { pw.clear(); if (visible) { Qt.callLater(function () { if (pw.visible) pw.focusInput() }); if (Wifi.passwordRetry) pw.fail() } }
                onSubmitted: function (t) { var s = wd.ssid; pw.clear(); Wifi.submitPassword(s, t) }
                onEscaped: { pw.clear(); Wifi.cancelPassword(); root.dismissed() }
                Connections { target: root; function onClosingChanged() { pw.clear() } }
            }
        }
    }
    MenuRow {
        id: hiddenRow
        property bool expanded: false
        visible: Wifi.wifiMessage.length === 0
        title: qsTr("Other network")
        accessibleName: qsTr("Join a hidden network")
        onActivated: { expanded = !expanded; if (expanded) Qt.callLater(function () { hidName.focusInput() }) }
        DeviceGlyph { kind: "plus"; color: hiddenRow.glyphColor; anchors.centerIn: parent }
    }
    Column {
        visible: hiddenRow.expanded && Wifi.wifiMessage.length === 0
        width: parent.width
        spacing: 6
        onVisibleChanged: if (!visible) hidPass.clear()
        PillField {
            id: hidName
            width: parent.width
            placeholder: qsTr("Network name")
            actionName: qsTr("Next")
            onSubmitted: hidPass.focusInput()
            onEscaped: { hidPass.clear(); hiddenRow.expanded = false; root.dismissed() }
        }
        PillField {
            id: hidPass
            width: parent.width
            secret: true
            allowEmpty: true
            actionName: qsTr("Join")
            placeholder: qsTr("Password, if it has one")
            onSubmitted: function (t) { if (hidName.text.length === 0) { hidName.focusInput(); return } Wifi.connectHidden(hidName.text, t); hidName.clear(); hidPass.clear(); hiddenRow.expanded = false }
            onEscaped: { hidPass.clear(); hiddenRow.expanded = false; root.dismissed() }
        }
    }
}
