// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A paired headphone or speaker: its tile, and under it (for the one playing, or on request) Music or Calls and
// the sections of the plugins that know this kind of device.
Column {
    id: bd
    required property string path
    required property string name
    required property string address
    required property string icon
    required property bool connected
    required property bool busy
    required property int battery
    required property var uuids
    required property string modalias
    required property string description
    // Audio.revision: evaluated again whenever the sound server changes.
    readonly property bool isOutput: Audio.revision >= 0 && bd.connected && Audio.bluetoothOutputActive(bd.address)
    // Plugins that know this kind of device (their declared matcher takes it) add their section here.
    readonly property var pluginFaces: Plugins.revision >= 0 && bd.connected ? Plugins.deviceFaces(bd.uuids || [], bd.modalias) : []
    readonly property var mainFace: pluginFaces.length > 0 ? pluginFaces[0] : null
    readonly property string pluginSummary: mainFace && mainFace.revision >= 0 ? mainFace.deviceSummary : ""
    readonly property bool hasDetails: bd.connected && (pluginFaces.length > 0 || (bd.isOutput && Audio.outputProfileCount > 0))
    // The device you are listening to opens with its details; the others on request.
    property bool expanded: bd.isOutput
    spacing: 6
    MenuRow {
        id: tile
        objectName: "btDevice"
        title: bd.name
        // A plugin's summary (the model and the battery) makes the row's second line.
        subtitle: bd.busy ? qsTr("Working…") : !bd.connected ? qsTr("Not connected") + (bd.battery >= 0 ? " · " + qsTr("%1 %").arg(bd.battery) : "")
                  : bd.pluginSummary.length > 0 ? (bd.isOutput ? qsTr("Playing") + "  ·  " : "") + bd.pluginSummary
                  : bd.battery < 0 ? (bd.isOutput ? qsTr("Playing sound") : qsTr("Connected"))
                  : bd.isOutput ? qsTr("Playing · %1 % battery").arg(bd.battery) : qsTr("Connected · %1 %").arg(bd.battery)
        emphasized: bd.isOutput
        ticked: !bd.busy
        accessibleName: bd.isOutput ? qsTr("%1, sound output").arg(bd.description) : bd.description
        accessibleHint: !bd.connected ? qsTr("Press Enter to connect")
                        : bd.isOutput ? qsTr("Press Delete to disconnect")
                        : qsTr("Press Enter to play sound here, Delete to disconnect")
        actionText: bd.connected ? qsTr("Disconnect") : ""
        onActivated: {
            if (bd.busy) return
            if (!bd.connected) Bluetooth.connectDevice(bd.path)
            else if (!bd.isOutput) Audio.useBluetoothOutput(bd.address)
        }
        onActionTriggered: if (!bd.busy) Bluetooth.disconnectDevice(bd.path)
        DeviceGlyph {
            anchors.centerIn: parent
            kind: bd.mainFace && bd.mainFace.deviceGlyph.length > 0 ? bd.mainFace.deviceGlyph : bd.icon === "audio-card" ? "speaker" : "headphones"
            color: tile.glyphColor
        }
        trailing: [
            Row {
                spacing: 6
                Spinner { visible: bd.busy; running: bd.busy; anchors.verticalCenter: parent.verticalCenter }
                Disclosure {
                    objectName: "btExpand"
                    visible: bd.hasDetails
                    open: bd.expanded
                    accessibleName: bd.expanded ? qsTr("Hide %1 settings").arg(bd.name) : qsTr("Show %1 settings").arg(bd.name)
                    onToggled: bd.expanded = !bd.expanded
                }
            }
        ]
    }
    // Music or calls, for the device that is playing.
    MenuSegmented {
        visible: bd.expanded && bd.isOutput && Audio.outputProfileCount > 0
        width: parent.width
        label: qsTr("Use %1 for").arg(bd.name)
        namePrefix: "profile_"
        // "Music" and "Calls" for the two kinds a headphone has; the full name is spoken and on hover.
        options: Audio.outputProfileList.map(function (p) {
            const n = p.name.toLowerCase()
            const short = n.indexOf("a2dp") >= 0 ? qsTr("Music")
                        : (n.indexOf("headset") >= 0 || n.indexOf("handsfree") >= 0 || n.indexOf("hfp") >= 0 || n.indexOf("hsp") >= 0) ? qsTr("Calls") : ""
            return { value: p.name, label: short || p.label, name: p.label }
        })
        current: { const a = Audio.outputProfileList.filter(function (p) { return p.active }); return a.length ? a[0].name : "" }
        onPicked: function (v) {
            const l = Audio.outputProfileList
            if (l.length) Audio.selectProfile(l[0].card, v, true)
        }
    }
    // The plugins' sections, grouped as one card that ends before the next device.
    Rectangle {
        objectName: "btDetails"
        visible: bd.expanded && bd.pluginFaces.length > 0
        width: parent.width
        height: visible ? details.implicitHeight + 16 : 0
        radius: Theme.radius(16)
        color: Theme.track
        Column {
            id: details
            y: 8
            width: parent.width
            spacing: 10
            Repeater {
                model: bd.expanded ? bd.pluginFaces : []
                delegate: PluginSection { required property var modelData; face: modelData; width: details.width }
            }
        }
    }
}
