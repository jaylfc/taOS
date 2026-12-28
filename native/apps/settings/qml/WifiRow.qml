// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

// One Wi-Fi network in the list: its strength, its name and state, what can be done, and the password when asked.
Item {
    id: net
    required property string ssid
    required property int strength
    required property bool secured
    required property bool active
    required property bool known
    required property bool connecting
    required property bool supported
    required property string description
    property var wifi
    property bool pageShown: true
    width: parent ? parent.width : 400
    // On a phone a network takes the whole height its buttons are laid out in, and the password row keeps its
    // reach clear of the buttons above and inside the list below. From the real heights: the font decides them.
    readonly property bool room: Look.phoneRoom(Window.width)
    readonly property real askGap: room ? Math.max(4, Math.ceil(Look.minHit - (netRow.height + ask.implicitHeight) / 2)) : 4
    readonly property real askBelow: room ? Math.max(8, Math.ceil((Look.minHit - ask.implicitHeight) / 2)) : 10
    readonly property bool narrow: width < 420 && buttons.implicitWidth > 120
    implicitHeight: (room ? netRow.height : netRow.implicitHeight) + (ask.visible ? askGap + ask.implicitHeight + askBelow : 0)
    readonly property bool asking: wifi.passwordSsid === ssid
    Accessible.role: Accessible.ListItem
    Accessible.name: ssid
    Accessible.description: description

    Rectangle { x: 18; width: parent.width - 36; height: 1; color: Look.hairline; visible: net.y > 0 }
    GridLayout {
        id: netRow
        x: 18; width: parent.width - 36
        height: Math.max(56, implicitHeight)
        columns: net.narrow ? 1 : 2
        columnSpacing: 14
        rowSpacing: 4
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: net.narrow ? 10 : 0
            spacing: 14
            Glyph {
                name: "wifi"; size: 20; stroke: 2
                color: net.active ? Look.accent : Look.text
                opacity: net.strength >= 66 ? 1 : net.strength >= 33 ? 0.7 : 0.45
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                TaosText { text: net.ssid; Layout.fillWidth: true; elide: Text.ElideRight; font.weight: Font.DemiBold }
                TaosText { text: net.description; Layout.fillWidth: true; font.pixelSize: Look.line; color: Look.textSecondary; elide: Text.ElideRight }
            }
            Glyph { visible: net.secured; name: "lock"; size: 14; color: Look.textTertiary }
        }
        RowLayout {
            id: buttons
            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
            Layout.bottomMargin: net.narrow ? 8 : 0
            spacing: 8
            PillButton { big: true; visible: net.active; text: qsTr("Disconnect"); onClicked: net.wifi.disconnectWifi() }
            PillButton { big: true; visible: net.known && !net.active; text: qsTr("Forget"); onClicked: net.wifi.forget(net.ssid) }
            PillButton {
                big: true
                visible: !net.active
                enabled: net.supported && !net.connecting
                text: net.connecting ? qsTr("Joining...") : qsTr("Join")
                onClicked: net.wifi.connectTo(net.ssid)
            }
        }
    }
    RowLayout {
        id: ask
        visible: net.asking
        x: 18; y: netRow.height + net.askGap; width: parent.width - 36
        spacing: 8
        TaosField {
            id: pw
            pill: true
            Layout.fillWidth: true
            Layout.preferredHeight: 36
            echoMode: TextInput.Password
            placeholderText: net.wifi.passwordRetry ? qsTr("Wrong password. Try again") : qsTr("Password")
            accessibleName: qsTr("Password for %1").arg(net.ssid)
            // The password leaves the field as it is handed over, and on anything that gives up on it.
            function send() { var t = text; text = ""; net.wifi.submitPassword(net.ssid, t) }
            onAccepted: send()
            onVisibleChanged: { text = ""; if (visible) forceActiveFocus() }
            Keys.onEscapePressed: { text = ""; net.wifi.cancelPassword() }
        }
        PillButton { big: true; text: qsTr("Cancel"); onClicked: { pw.text = ""; net.wifi.cancelPassword() } }
        PillButton { big: true; variant: "primary"; text: qsTr("Join"); onClicked: pw.send() }
    }
    onPageShownChanged: if (!pageShown) pw.text = ""
}
