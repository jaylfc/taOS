// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The microphone: its level and mute, the live meter, which one is used, and its card's modes.
Column {
    id: root
    width: parent ? parent.width : 360
    spacing: 8

    SectionLabel { text: qsTr("Microphone") }
    PanelNote { visible: Audio.available && !Audio.hasInput; text: qsTr("No microphone found") }
    PanelSlider {
        visible: Audio.hasInput
        sliderId: "micVolume"
        muteId: "muteInput"
        glyph: "mic"
        label: qsTr("Input volume")
        muteLabel: qsTr("Mute microphone")
        value: Audio.inputPercent
        muted: Audio.inputMuted
        onMoved: function (v) { Audio.setInputPercent(v) }
        onMuteToggled: function (m) { Audio.setInputMuted(m) }
    }
    LevelMeter {
        visible: Audio.hasInput
        x: 16
        width: parent.width - 32
        level: Audio.micLevel
        muted: Audio.inputMuted
    }
    Repeater {
        model: Audio.available ? Audio.inputs : null
        delegate: AudioChoiceRow { width: root.width; glyph: "mic"; onActivated: Audio.selectInput(choiceId) }
    }
    AudioProfiles {
        show: Audio.inputProfileCount > 0
        title: qsTr("Mode for %1").arg(Audio.inputProfileTitle)
        model: Audio.inputProfiles
        output: false
    }
}
