// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// Shared body of the sound menu, used by both taos-bar (AudioMenu.qml) and taos-dock (QuickSettings.qml):
// the volume, what to play through (with each Bluetooth headphone's own settings), the microphone, and
// pairing a new device.
Column {
    id: root
    objectName: "audioMenuBody"
    property bool pairing: false
    property bool showBack: false      // quick settings has somewhere to go back to
    signal back()
    onPairingChanged: { Bluetooth.setAgent(pairing); Bluetooth.setScan(pairing) }
    Component.onDestruction: if (pairing) { Bluetooth.setScan(false); Bluetooth.setAgent(false) }
    readonly property bool btLive: Bluetooth.switchVisible && Bluetooth.powered
    spacing: 8

    PanelHeader {
        title: qsTr("Sound")
        showBack: root.showBack
        backName: qsTr("Back to quick settings")
        onBack: root.back()
    }
    PanelNote {
        visible: Audio.message.length > 0 || !Audio.hasOutput
        text: Audio.message.length > 0 ? Audio.message : qsTr("No sound output found. Plug in speakers or headphones, or connect a Bluetooth device.")
    }
    PanelSlider {
        visible: Audio.hasOutput
        sliderId: "audioVolume"
        muteId: "muteOutput"
        label: qsTr("Output volume")
        muteLabel: qsTr("Mute output")
        level: Audio.level
        value: Audio.percent
        muted: Audio.muted
        onMoved: function (v) { Audio.setPercent(v) }
        onMuteToggled: function (m) { Audio.setMuted(m) }
    }

    // ---- Play through ----
    Item {
        width: parent.width
        height: Math.max(through.implicitHeight, btPower.visible ? 25 : 0)
        SectionLabel { id: through; anchors.bottom: parent.bottom; text: qsTr("Play through"); width: implicitWidth }
        // The radio's switch sits with what it brings.
        Row {
            id: btPower
            objectName: "btHeading"
            visible: Bluetooth.switchVisible
            anchors.right: parent.right; anchors.bottom: parent.bottom
            spacing: 8
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Bluetooth")
                color: Theme.textSecondary
                font.family: Theme.fontStack; font.pixelSize: Theme.fontSize
                Accessible.ignored: true
            }
            MenuSwitch {
                label: qsTr("Bluetooth")
                checked: Bluetooth.powered
                onToggled: function (on) { Bluetooth.setPowered(on) }
            }
        }
    }
    PanelNote {
        visible: Bluetooth.switchVisible && !Bluetooth.powered
        text: qsTr("Bluetooth is off. Turn it on to use wireless headphones and speakers.")
    }
    Repeater {
        model: root.btLive ? Bluetooth.pairedAudio : null
        delegate: BtAudioDevice { width: root.width }
    }
    // Wired, HDMI and USB outputs. A Bluetooth output is shown once, above, when that part is there (the menu
    // falls back to listing it here when BlueZ is not).
    Repeater {
        model: Audio.available ? Audio.outputs : null
        delegate: AudioChoiceRow {
            width: root.width
            visible: !(icon === "bluetooth" && root.btLive)
            onActivated: Audio.selectOutput(choiceId)
        }
    }
    // Profile: only when there is something to choose (a Bluetooth output's choice is under its own row).
    AudioProfiles {
        show: Audio.outputProfileCount > 0 && !(Audio.outputBluetooth && root.btLive)
        title: qsTr("Mode for %1").arg(Audio.outputProfileTitle)
        model: Audio.outputBluetooth && root.btLive ? null : Audio.outputProfiles
        output: true
    }
    PanelNote {
        visible: root.btLive && Bluetooth.pairedAudioCount === 0 && !root.pairing
        text: qsTr("No wireless headphones or speakers yet")
    }

    AudioInput { visible: Audio.available }

    AudioPairing {
        visible: root.btLive || root.pairing
        width: parent.width
        live: root.btLive
        pairing: root.pairing
        onAsked: function (on) { root.pairing = on }
    }

    // ---- Errors, in plain words ----
    ErrorNote { width: parent.width; text: Bluetooth.errorText; onDismissed: Bluetooth.clearError() }
    ErrorNote { width: parent.width; text: Audio.errorText; onDismissed: Audio.clearError() }
}
