// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The sound menu: output volume and mute, the outputs that are plugged in (a
// tick on the current one), a profile choice where it matters (Bluetooth
// music or headset, analog or HDMI), then the microphone with a live level.
MenuFrame {
    id: root
    title: qsTr("Sound")
    // "Pair new device" is open: look for devices only while it is.
    property bool pairing: false
    onPairingChanged: Bluetooth.setScan(pairing)
    Component.onDestruction: if (pairing) Bluetooth.setScan(false)

    Component.onCompleted: forceActiveFocus()

    // ---- Output ----
    Item {
        width: parent.width
        height: 32
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Output")
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.Bold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
    }
    Text {
        visible: Audio.message.length > 0 || !Audio.hasOutput
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 6
        wrapMode: Text.WordWrap
        text: Audio.message.length > 0 ? Audio.message : qsTr("No sound output found. Plug in speakers or headphones, or connect a Bluetooth device.")
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Row {
        visible: Audio.hasOutput
        width: parent.width
        height: 30
        leftPadding: 12; rightPadding: 12
        spacing: 10
        MuteButton { anchors.verticalCenter: parent.verticalCenter; glyph: "speaker"; level: Audio.level; muted: Audio.muted; label: qsTr("Mute output"); onToggled: function (m) { Audio.setMuted(m) } }
        LevelSlider {
            width: parent.width - 24 - 28 - 44 - 20
            anchors.verticalCenter: parent.verticalCenter
            label: qsTr("Output volume")
            value: Audio.percent
            dimmed: Audio.muted
            onMoved: function (v) { Audio.setPercent(v) }
        }
        Text {
            width: 44
            anchors.verticalCenter: parent.verticalCenter
            horizontalAlignment: Text.AlignRight
            text: Audio.muted ? qsTr("Muted") : Audio.percent + "%"
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 12; font.features: { "tnum": 1 }
            Accessible.ignored: true
        }
    }
    Repeater {
        model: Audio.available ? Audio.outputs : null
        delegate: MenuRow {
            id: od
            required property string choiceId
            required property string label
            required property string detail
            required property string icon
            required property bool active
            required property string description
            title: od.label
            subtitle: od.detail
            accessibleName: od.description
            emphasized: od.active
            onActivated: Audio.selectOutput(od.choiceId)
            DeviceGlyph { kind: od.icon; anchors.centerIn: parent; color: od.active ? Theme.text : Theme.textSecondary }
            trailing: [ CheckGlyph { visible: od.active; anchors.verticalCenter: parent.verticalCenter } ]
        }
    }
    // Profile: only when there is something to choose.
    Item {
        visible: Audio.outputProfileCount > 0
        width: parent.width
        height: visible ? 26 : 0
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Mode for %1").arg(Audio.outputProfileTitle)
            elide: Text.ElideRight
            width: parent.width - 20
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
    }
    Repeater {
        model: Audio.outputProfiles
        delegate: MenuRow {
            id: pd
            required property int card
            required property string name
            required property string label
            required property bool active
            title: pd.label
            accessibleName: pd.active ? qsTr("%1, selected").arg(pd.label) : pd.label
            emphasized: pd.active
            onActivated: Audio.selectProfile(pd.card, pd.name, true)
            trailing: [ CheckGlyph { visible: pd.active; anchors.verticalCenter: parent.verticalCenter } ]
        }
    }

    // ---- Bluetooth: paired headphones and speakers, pairing a new one, AirPods ----
    Rectangle { visible: Bluetooth.switchVisible; width: parent.width; height: 1; color: Theme.stroke; opacity: 0.8 }
    Item {
        objectName: "btHeading"
        visible: Bluetooth.switchVisible
        width: parent.width
        height: visible ? 32 : 0
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Bluetooth devices")
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.Bold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        MenuSwitch {
            anchors.right: parent.right; anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            label: qsTr("Bluetooth")
            checked: Bluetooth.powered
            onToggled: function (on) { Bluetooth.setPowered(on) }
        }
    }
    Text {
        visible: Bluetooth.switchVisible && !Bluetooth.powered
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 6
        wrapMode: Text.WordWrap
        text: qsTr("Bluetooth is off. Turn it on to use wireless headphones and speakers.")
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    // A pairing question (from "Pair new device" or from a device that asks by itself): shown whenever
    // there is one, so it is never hidden in a closed part of the menu.
    BtRequestCard { objectName: "btRequest"; width: parent.width }
    Repeater {
        model: Bluetooth.switchVisible && Bluetooth.powered ? Bluetooth.pairedAudio : null
        delegate: Column {
            id: bd
            required property string path
            required property string name
            required property string address
            required property string icon
            required property bool connected
            required property bool busy
            required property bool airpods
            required property int battery
            required property string description
            // Audio.revision: evaluated again whenever the sound server changes.
            readonly property bool isOutput: Audio.revision >= 0 && bd.connected && Audio.bluetoothOutputActive(bd.address)
            readonly property bool showPods: bd.airpods && bd.connected && AirPods.present && AirPods.device === bd.path
            width: parent.width
            spacing: 4
            MenuRow {
                objectName: "btDevice"
                title: bd.name
                subtitle: (bd.busy ? qsTr("Working…") : !bd.connected ? qsTr("Not connected")
                           : bd.isOutput ? qsTr("Connected, playing sound") : qsTr("Connected"))
                          + (bd.battery >= 0 && !bd.showPods ? "  ·  " + bd.battery + "%" : "")
                emphasized: bd.isOutput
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
                    kind: bd.airpods ? "earbuds" : bd.icon === "audio-card" ? "speaker" : "headphones"
                    color: bd.connected ? Theme.accent : Theme.textSecondary
                }
                trailing: [
                    Spinner { visible: bd.busy; running: bd.busy },
                    CheckGlyph { visible: bd.isOutput && !bd.busy; anchors.verticalCenter: parent.verticalCenter }
                ]
            }
            AirPodsPanel { objectName: "airpodsPanel"; visible: bd.showPods; width: parent.width }
        }
    }
    Text {
        visible: Bluetooth.switchVisible && Bluetooth.powered && Bluetooth.pairedAudioCount === 0 && !root.pairing
        width: parent.width
        leftPadding: 10; bottomPadding: 2
        text: qsTr("No wireless headphones or speakers yet")
        color: Theme.textTertiary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    MenuRow {
        objectName: "btPairNew"
        visible: Bluetooth.switchVisible && Bluetooth.powered
        title: root.pairing ? qsTr("Done") : qsTr("Pair new device…")
        accessibleHint: root.pairing ? qsTr("Stop looking for devices") : qsTr("Look for headphones and speakers in pairing mode")
        onActivated: root.pairing = !root.pairing
        DeviceGlyph { anchors.centerIn: parent; kind: root.pairing ? "bluetooth" : "plus"; color: Theme.textSecondary }
        trailing: [ Spinner { visible: root.pairing && Bluetooth.discovering; running: visible } ]
    }
    Column {
        visible: root.pairing && Bluetooth.powered
        width: parent.width
        spacing: 4
        Text {
            width: parent.width
            leftPadding: 10; rightPadding: 10; bottomPadding: 4
            wrapMode: Text.WordWrap
            text: qsTr("Put the device in pairing mode. For AirPods, open the case near this computer and hold the button on the back until the light flashes white.")
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 11
        }
        Repeater {
            model: root.pairing ? Bluetooth.nearby : null
            delegate: MenuRow {
                id: nd
                required property string path
                required property string name
                required property bool busy
                required property bool airpods
                required property string description
                objectName: "btNearby"
                title: nd.name
                subtitle: nd.busy ? qsTr("Pairing…") : qsTr("Not paired")
                accessibleName: nd.description
                accessibleHint: qsTr("Press Enter to pair")
                actionText: qsTr("Pair")
                actionAlways: true
                onActivated: if (!nd.busy) Bluetooth.pair(nd.path)
                onActionTriggered: if (!nd.busy) Bluetooth.pair(nd.path)
                DeviceGlyph { anchors.centerIn: parent; kind: nd.airpods ? "earbuds" : "bluetooth"; color: Theme.textTertiary }
                trailing: [ Spinner { visible: nd.busy; running: nd.busy } ]
            }
        }
        Text {
            visible: Bluetooth.nearbyCount === 0
            width: parent.width
            leftPadding: 10; bottomPadding: 4
            text: qsTr("Looking for devices…")
            color: Theme.textTertiary
            font.family: root.fontFamily; font.pixelSize: 12
        }
    }
    Rectangle {
        visible: Bluetooth.errorText.length > 0
        width: parent.width
        height: visible ? btErr.implicitHeight + 16 : 0
        radius: 8
        color: Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.14)
        Accessible.role: Accessible.AlertMessage
        Accessible.name: Bluetooth.errorText
        Text { id: btErr; anchors.fill: parent; anchors.margins: 8; wrapMode: Text.WordWrap; text: Bluetooth.errorText; color: Theme.text; font.family: root.fontFamily; font.pixelSize: 12 }
        MouseArea { anchors.fill: parent; onClicked: Bluetooth.clearError() }
    }

    Rectangle { visible: Audio.available; width: parent.width; height: 1; color: Theme.stroke; opacity: 0.8 }

    // ---- Input ----
    Item {
        visible: Audio.available
        width: parent.width
        height: visible ? 32 : 0
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Input")
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.Bold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
    }
    Text {
        visible: Audio.available && !Audio.hasInput
        width: parent.width
        leftPadding: 10; rightPadding: 10; bottomPadding: 6
        wrapMode: Text.WordWrap
        text: qsTr("No microphone found")
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Column {
        visible: Audio.hasInput
        width: parent.width
        spacing: 4
        Row {
            width: parent.width
            height: 22
            leftPadding: 12; rightPadding: 12
            spacing: 10
            Item { width: 28; height: 1 }
            LevelMeter {
                width: parent.width - 24 - 28 - 10
                anchors.verticalCenter: parent.verticalCenter
                level: Audio.micLevel
                muted: Audio.inputMuted
            }
        }
        Row {
            width: parent.width
            height: 28
            leftPadding: 12; rightPadding: 12
            spacing: 10
            MuteButton { anchors.verticalCenter: parent.verticalCenter; glyph: "mic"; muted: Audio.inputMuted; label: qsTr("Mute microphone"); onToggled: function (m) { Audio.setInputMuted(m) } }
            LevelSlider {
                width: parent.width - 24 - 28 - 44 - 20
                anchors.verticalCenter: parent.verticalCenter
                label: qsTr("Input volume")
                value: Audio.inputPercent
                dimmed: Audio.inputMuted
                onMoved: function (v) { Audio.setInputPercent(v) }
            }
            Text {
                width: 44
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignRight
                text: Audio.inputPercent + "%"
                color: Theme.textSecondary
                font.family: root.fontFamily; font.pixelSize: 12; font.features: { "tnum": 1 }
                Accessible.ignored: true
            }
        }
    }
    Repeater {
        model: Audio.available ? Audio.inputs : null
        delegate: MenuRow {
            id: id_
            required property string choiceId
            required property string label
            required property string detail
            required property string icon
            required property bool active
            required property string description
            title: id_.label
            subtitle: id_.detail
            accessibleName: id_.description
            emphasized: id_.active
            onActivated: Audio.selectInput(id_.choiceId)
            DeviceGlyph { kind: id_.icon; anchors.centerIn: parent; color: id_.active ? Theme.text : Theme.textSecondary }
            trailing: [ CheckGlyph { visible: id_.active; anchors.verticalCenter: parent.verticalCenter } ]
        }
    }
    Item {
        visible: Audio.inputProfileCount > 0
        width: parent.width
        height: visible ? 26 : 0
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Mode for %1").arg(Audio.inputProfileTitle)
            elide: Text.ElideRight
            width: parent.width - 20
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold
        }
    }
    Repeater {
        model: Audio.inputProfiles
        delegate: MenuRow {
            id: ip
            required property int card
            required property string name
            required property string label
            required property bool active
            title: ip.label
            accessibleName: ip.active ? qsTr("%1, selected").arg(ip.label) : ip.label
            emphasized: ip.active
            onActivated: Audio.selectProfile(ip.card, ip.name, false)
            trailing: [ CheckGlyph { visible: ip.active; anchors.verticalCenter: parent.verticalCenter } ]
        }
    }

    // ---- Errors, in plain words ----
    Rectangle {
        id: errBox
        visible: Audio.errorText.length > 0
        width: parent.width
        height: visible ? errLabel.implicitHeight + 16 : 0
        radius: 8
        color: Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.14)
        Accessible.role: Accessible.AlertMessage
        Accessible.name: Audio.errorText
        Text {
            id: errLabel
            anchors.fill: parent; anchors.margins: 8
            wrapMode: Text.WordWrap
            text: Audio.errorText
            color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 12
        }
        MouseArea { anchors.fill: parent; onClicked: Audio.clearError() }
    }
    Item { width: 1; height: 2 }

    // Spoken, not shown.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Audio; function onAnnouncement(t) { MenuHost.announce(live, t) } }
    Connections { target: Bluetooth; function onAnnouncement(t) { MenuHost.announce(live, t) } }
    Connections { target: AirPods; function onAnnouncement(t) { MenuHost.announce(live, t) } }
}
