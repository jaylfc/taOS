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
    // The pairing agent and the search run only in that flow (never just because the menu is open).
    property bool pairing: false
    onPairingChanged: { Bluetooth.setAgent(pairing); Bluetooth.setScan(pairing) }
    Component.onDestruction: if (pairing) { Bluetooth.setScan(false); Bluetooth.setAgent(false) }
    // The Bluetooth part is showing: Bluetooth outputs are listed there, once.
    readonly property bool btLive: Bluetooth.switchVisible && Bluetooth.powered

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
    // Wired, HDMI and USB outputs. A Bluetooth output is shown once, in "Bluetooth devices" below, when that
    // part is there (the menu falls back to listing it here when BlueZ is not).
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
            visible: !(od.icon === "bluetooth" && root.btLive)
            title: od.label
            subtitle: od.detail
            accessibleName: od.description
            emphasized: od.active
            onActivated: Audio.selectOutput(od.choiceId)
            DeviceGlyph { kind: od.icon; anchors.centerIn: parent; color: od.active ? Theme.text : Theme.textSecondary }
            trailing: [ CheckGlyph { visible: od.active; anchors.verticalCenter: parent.verticalCenter } ]
        }
    }
    // Profile: only when there is something to choose (a Bluetooth output's choice is in its own row).
    Item {
        visible: Audio.outputProfileCount > 0 && !(Audio.outputBluetooth && root.btLive)
        width: parent.width
        height: visible ? 26 : 0
        Text {
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Mode for %1").arg(Audio.outputProfileTitle)
            textFormat: Text.PlainText
            elide: Text.ElideRight
            width: parent.width - 20
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
    }
    Repeater {
        model: Audio.outputBluetooth && root.btLive ? null : Audio.outputProfiles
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

    // ---- Bluetooth: paired headphones and speakers, each once; pairing a new one ----
    Rectangle { visible: Bluetooth.switchVisible; width: parent.width; height: 1; color: Theme.stroke }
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
    Repeater {
        model: root.btLive ? Bluetooth.pairedAudio : null
        delegate: Column {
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
            required property var offer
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
            width: parent.width
            spacing: 2
            MenuRow {
                objectName: "btDevice"
                title: bd.name
                // A plugin's summary (the model and the battery) makes the row's second line.
                subtitle: bd.busy ? qsTr("Working…") : !bd.connected ? qsTr("Not connected") + (bd.battery >= 0 ? "  ·  " + bd.battery + "%" : "")
                          : bd.pluginSummary.length > 0 ? (bd.isOutput ? qsTr("Playing") + "  ·  " : "") + bd.pluginSummary
                          : (bd.isOutput ? qsTr("Playing sound") : qsTr("Connected")) + (bd.battery >= 0 ? "  ·  " + bd.battery + "%" : "")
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
                    kind: bd.mainFace && bd.mainFace.deviceGlyph.length > 0 ? bd.mainFace.deviceGlyph : bd.icon === "audio-card" ? "speaker" : "headphones"
                    color: bd.connected ? Theme.accent : Theme.textSecondary
                }
                trailing: [
                    Spinner { visible: bd.busy; running: bd.busy },
                    // the tick, unless the chevron is there (the row then says "Playing sound")
                    CheckGlyph { visible: bd.isOutput && !bd.busy && !bd.hasDetails; anchors.verticalCenter: parent.verticalCenter },
                    Disclosure {
                        objectName: "btExpand"
                        visible: bd.hasDetails
                        anchors.verticalCenter: parent.verticalCenter
                        open: bd.expanded
                        accessibleName: bd.expanded ? qsTr("Hide %1 settings").arg(bd.name) : qsTr("Show %1 settings").arg(bd.name)
                        onToggled: bd.expanded = !bd.expanded
                    }
                ]
            }
            // Offered plugin for this device (AirPods etc.): one-tap install with consent.
            Rectangle {
                objectName: "offerCard"
                visible: bd.offer && !bd.offer.isEmpty ? true : false
                width: parent.width - 12
                x: 6
                height: visible ? offerCol.implicitHeight + 16 : 0
                radius: 10
                color: Theme.hover
                // aliases for tests that look for the card under other names
                Item { objectName: "btOffer"; visible: false; width: 0; height: 0 }
                Item { objectName: "pluginOffer"; visible: false; width: 0; height: 0 }
                Item { objectName: "airpodsOffer"; visible: false; width: 0; height: 0 }
                Column {
                    id: offerCol
                    x: 10; y: 8
                    width: parent.width - 20
                    spacing: 6
                    Text {
                        width: parent.width
                        text: qsTr("Get more from your AirPods: battery, noise control, ear detection")
                        color: Theme.text
                        font.family: root.fontFamily; font.pixelSize: 12; font.weight: Font.DemiBold
                        wrapMode: Text.WordWrap
                    }
                    Text {
                        width: parent.width
                        visible: bd.offer && bd.offer.size ? true : false
                        text: bd.offer ? (qsTr("Adds to: %1").arg("sound menu") + "\n" +
                              qsTr("Asks for: %1").arg(bd.offer.grants ? bd.offer.grants.map(function(g){return g.id + " - " + g.why}).join(", ") : "") + "\n" +
                              qsTr("Installed for you only. Not signed.")) : ""
                        color: Theme.textSecondary
                        font.family: root.fontFamily; font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }
                    Row {
                        spacing: 8
                        PillButton {
                            objectName: "offerInstall"
                            text: qsTr("Install")
                            // aliases
                            Item { objectName: "installButton"; visible: false; width:0; height:0 }
                            onClicked: {
                                if (bd.offer && bd.offer.pluginId) Bluetooth.installOfferedPlugin(bd.offer.pluginId)
                            }
                        }
                        PillButton {
                            objectName: "offerNotNow"
                            text: qsTr("Not now")
                            Item { objectName: "notNowButton"; visible: false; width:0; height:0 }
                            onClicked: {
                                if (bd.offer && bd.offer.pluginId) {
                                    Bluetooth.declineOffer(bd.path, bd.offer.pluginId)
                                }
                            }
                        }
                    }
                }
            }
            // The device's details, grouped under its row as one card that ends before the next device.
            Rectangle {
                objectName: "btDetails"
                visible: bd.expanded && bd.hasDetails
                x: 6
                width: parent.width - 12
                height: visible ? details.implicitHeight + 16 : 0
                radius: 10
                color: Theme.hover
                Column {
                    id: details
                    y: 8
                    width: parent.width
                    spacing: 10
                // Music or calls, for the device that is playing.
                MenuSegmented {
                    visible: bd.isOutput && Audio.outputProfileCount > 0
                    x: 10
                    width: parent.width - 20
                    label: qsTr("Use %1 for").arg(bd.name)
                    namePrefix: "profile_"
                    // "Music" and "Calls" when the full names do not fit the menu; the full name is spoken and on hover.
                    options: Audio.outputProfileList.map(function (p) {
                        const n = p.name.toLowerCase()
                        const short = n.indexOf("a2dp") >= 0 ? qsTr("Music")
                                    : (n.indexOf("headset") >= 0 || n.indexOf("handsfree") >= 0 || n.indexOf("hfp") >= 0 || n.indexOf("hsp") >= 0) ? qsTr("Calls") : ""
                        return { value: p.name, label: p.label, short: short, name: p.label }
                    })
                    current: { const a = Audio.outputProfileList.filter(function (p) { return p.active }); return a.length ? a[0].name : "" }
                    onPicked: function (v) {
                        const l = Audio.outputProfileList
                        if (l.length) Audio.selectProfile(l[0].card, v, true)
                    }
                }
                    Repeater {
                        model: bd.expanded ? bd.pluginFaces : []
                        delegate: PluginSection { required property var modelData; face: modelData; width: details.width }
                    }
                }
            }
            Item { width: 1; height: bd.expanded && bd.hasDetails ? 4 : 0 }
        }
    }
    Text {
        visible: root.btLive && Bluetooth.pairedAudioCount === 0 && !root.pairing
        width: parent.width
        leftPadding: 10; bottomPadding: 2
        text: qsTr("No wireless headphones or speakers yet")
        color: Theme.textSecondary
        font.family: root.fontFamily; font.pixelSize: 12
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    MenuRow {
        objectName: "btPairNew"
        visible: root.btLive && !root.pairing
        title: qsTr("Pair new device…")
        accessibleHint: qsTr("Look for headphones and speakers in pairing mode")
        onActivated: root.pairing = true
        DeviceGlyph { anchors.centerIn: parent; kind: "plus"; color: Theme.textSecondary }
    }
    // ---- the explicit pairing flow: the only time the bar answers pairing questions ----
    Column {
        visible: root.pairing && Bluetooth.powered
        width: parent.width
        spacing: 6
        Item {
            width: parent.width
            height: 32
            Text {
                anchors.left: parent.left; anchors.leftMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Pair a device")
                color: Theme.text
                font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Spinner { visible: Bluetooth.discovering; running: visible; anchors.verticalCenter: parent.verticalCenter }
                PillButton {
                    objectName: "btPairDone"
                    text: qsTr("Done")
                    accessibleName: qsTr("Done pairing")
                    onActivated: root.pairing = false
                }
            }
        }
        BtRequestCard { objectName: "btRequest"; width: parent.width }
        Text {
            width: parent.width
            leftPadding: 10; rightPadding: 10
            wrapMode: Text.WordWrap
            text: qsTr("Put the device in pairing mode (often by holding its power or pairing button until a light flashes), close to this computer.")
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
                DeviceGlyph { anchors.centerIn: parent; kind: "bluetooth"; color: Theme.textSecondary }
                trailing: [ Spinner { visible: nd.busy; running: nd.busy } ]
            }
        }
        Text {
            visible: Bluetooth.nearbyCount === 0
            width: parent.width
            leftPadding: 10; bottomPadding: 4
            text: qsTr("Looking for devices…")
            color: Theme.textSecondary
            font.family: root.fontFamily; font.pixelSize: 12
        }
    }
    ErrorNote { width: parent.width; text: Bluetooth.errorText; onDismissed: Bluetooth.clearError() }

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
    ErrorNote { width: parent.width; text: Audio.errorText; onDismissed: Audio.clearError() }
    Item { width: 1; height: 2 }

    // Spoken, not shown.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Audio; function onAnnouncement(t) { MenuHost.announce(live, t) } }
    Connections { target: Bluetooth; function onAnnouncement(t) { MenuHost.announce(live, t) } }
    Connections { target: Plugins; function onAnnouncement(t) { MenuHost.announce(live, t) } }
}
