// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The Bluetooth page: your devices, then what is nearby with a Pair button.
Column {
    id: root
    width: parent ? parent.width : 360
    spacing: 8
    readonly property bool live: Bluetooth.message.length === 0
    function kindOf(icon) {
        if (icon === "audio-headphones" || icon === "audio-headset") return "headphones"
        if (icon === "audio-card") return "speaker"
        if (icon === "input-mouse") return "mouse"
        return icon === "input-keyboard" ? "keyboard" : "bluetooth"
    }

    PanelNote { visible: !root.live; text: Bluetooth.message }
    SectionLabel { visible: root.live; text: qsTr("Your devices") }
    Repeater {
        model: root.live ? Bluetooth.paired : null
        delegate: MenuRow {
            id: pd
            required property string path
            required property string name
            required property string icon
            required property bool connected
            required property bool busy
            required property int battery
            required property string description
            width: root.width
            title: pd.name
            subtitle: (pd.busy ? qsTr("Working…") : pd.connected ? qsTr("Connected") : qsTr("Not connected"))
                      + (pd.battery >= 0 ? " · " + qsTr("%1 %").arg(pd.battery) : "")
            emphasized: pd.connected
            ticked: !pd.busy
            accessibleName: pd.description
            accessibleHint: qsTr("Press Enter to %1, Delete to forget").arg(pd.connected ? qsTr("disconnect") : qsTr("connect"))
            actionText: qsTr("Forget")
            onActivated: if (!pd.busy) { pd.connected ? Bluetooth.disconnectDevice(pd.path) : Bluetooth.connectDevice(pd.path) }
            onActionTriggered: Bluetooth.forget(pd.path)
            DeviceGlyph { anchors.centerIn: parent; kind: root.kindOf(pd.icon); color: pd.glyphColor }
            trailing: [ Spinner { visible: pd.busy; running: pd.busy } ]
        }
    }
    PanelNote { visible: root.live && Bluetooth.pairedCount === 0; text: qsTr("No paired devices") }
    Item {
        visible: root.live && (Bluetooth.discovering || Bluetooth.nearbyCount > 0)
        width: parent.width
        height: nearbyLabel.implicitHeight
        SectionLabel {
            id: nearbyLabel
            text: qsTr("Nearby")
            Accessible.name: Bluetooth.discovering ? qsTr("Nearby, looking for devices") : qsTr("Nearby")
        }
        Spinner { visible: Bluetooth.discovering; running: Bluetooth.discovering; anchors.right: parent.right; anchors.rightMargin: 12; anchors.bottom: parent.bottom }
    }
    Repeater {
        model: root.live ? Bluetooth.nearby : null
        delegate: MenuRow {
            id: nd
            required property string path
            required property string name
            required property string icon
            required property bool busy
            required property string description
            width: root.width
            title: nd.name
            subtitle: nd.busy ? qsTr("Pairing…") : qsTr("Not paired")
            accessibleName: nd.description
            accessibleHint: qsTr("Press Enter to pair")
            actionText: qsTr("Pair")
            actionAlways: true
            onActivated: if (!nd.busy) Bluetooth.pair(nd.path)
            onActionTriggered: if (!nd.busy) Bluetooth.pair(nd.path)
            DeviceGlyph { anchors.centerIn: parent; kind: root.kindOf(nd.icon); color: nd.glyphColor }
            trailing: [ Spinner { visible: nd.busy; running: nd.busy } ]
        }
    }
}
