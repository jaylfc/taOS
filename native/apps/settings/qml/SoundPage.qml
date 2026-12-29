// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "sound"
    readonly property var audio: Settings.audio
    readonly property var sounds: Settings.sounds
    phase: !audio.available ? "error" : "ready"
    message: qsTr("The sound system is not answering. Sound settings appear when it is back.")
    canRetry: false

    property int outIdx: Settings.activeRow(audio.outputs)
    property int inIdx: Settings.activeRow(audio.inputs)
    Connections {
        target: page.audio
        function onChanged() { page.outIdx = Settings.activeRow(page.audio.outputs); page.inIdx = Settings.activeRow(page.audio.inputs) }
    }
    Note { tone: "danger"; text: page.audio.errorText }
    Note { visible: page.audio.message.length > 0; text: page.audio.message }
    SettingGroup {
        heading: qsTr("Output")
        visible: page.audio.hasOutput
        SettingRow {
            settingId: "sound.output"
            Picker {
                label: qsTr("Output")
                model: page.audio.outputs
                textRole: "label"
                currentIndex: page.outIdx
                onActivated: (i) => page.audio.selectOutput(page.audio.outputs.data(page.audio.outputs.index(i, 0), Qt.UserRole + 1))
            }
        }
        SettingRow {
            settingId: "sound.volume"
            description: qsTr("%1%").arg(page.audio.percent)
            SettingSlider { label: qsTr("Volume"); value: page.audio.percent; onChangedByPerson: (v) => page.audio.setPercent(v) }
        }
        SettingRow {
            settingId: "sound.mute"
            TaosSwitch { label: qsTr("Mute"); checked: page.audio.muted; onFlipped: (on) => page.audio.setMuted(on) }
        }
    }
    SettingGroup {
        heading: qsTr("Input")
        visible: page.audio.hasInput
        SettingRow {
            settingId: "sound.input"
            Picker {
                label: qsTr("Input")
                model: page.audio.inputs
                textRole: "label"
                currentIndex: page.inIdx
                onActivated: (i) => page.audio.selectInput(page.audio.inputs.data(page.audio.inputs.index(i, 0), Qt.UserRole + 1))
            }
        }
        SettingRow {
            settingId: "sound.inputVolume"
            description: qsTr("%1%").arg(page.audio.inputPercent)
            SettingSlider { label: qsTr("Input volume"); value: page.audio.inputPercent; onChangedByPerson: (v) => page.audio.setInputPercent(v) }
        }
        SettingRow {
            settingId: "sound.inputMute"
            TaosSwitch { label: qsTr("Mute microphone"); checked: page.audio.inputMuted; onFlipped: (on) => page.audio.setInputMuted(on) }
        }
    }
    Note { visible: !page.audio.hasOutput && !page.audio.hasInput; text: qsTr("No sound devices were found.") }
    Note { tone: "danger"; text: page.sounds.errorText }
    SettingGroup {
        heading: qsTr("Sound effects")
        SettingRow {
            settingId: "sound.theme"
            Picker {
                id: themePick
                label: qsTr("Sound theme")
                model: page.sounds.themes
                textRole: "name"
                currentIndex: { for (let i = 0; i < page.sounds.themes.length; ++i) if (page.sounds.themes[i].active) return i; return 0 }
                onActivated: (i) => page.sounds.setTheme(page.sounds.themes[i].id)
            }
        }
        SettingRow {
            settingId: "sound.feedback"
            TaosSwitch { label: qsTr("Play feedback when volume changes"); checked: page.sounds.volumeFeedback; onFlipped: (on) => page.sounds.setVolumeFeedback(on) }
        }
        SettingRow {
            settingId: "sound.alertVolume"
            description: qsTr("%1% of the output volume").arg(page.sounds.alertVolume)
            SettingSlider { label: qsTr("Alert volume"); value: page.sounds.alertVolume; onChangedByPerson: (v) => page.sounds.setAlertVolume(v) }
        }
    }
    SettingGroup {
        settingId: "sound.alert"
        heading: qsTr("Alert sound")
        footnote: page.sounds.decoderAvailable ? qsTr("Select a sound to hear it. Imported sounds can be up to 5 MB and 5 seconds.") : qsTr("Importing needs ffmpeg, which is not installed.")
        AlertList { width: parent.width }
        Item {
            width: parent.width
            readonly property bool narrow: width < 480
            height: importGrid.implicitHeight + 24
            Rectangle { x: 18; width: parent.width - 36; height: 1; color: Look.hairline }
            DropArea {
                id: drop
                anchors.fill: parent
                keys: ["text/uri-list"]
                onDropped: (d) => { if (d.hasUrls && d.urls.length) page.sounds.importFile(d.urls[0].toString().replace("file://", "")) }
            }
            GridLayout {
                id: importGrid
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 18; rightMargin: 18 }
                columns: parent.narrow ? 2 : 4
                columnSpacing: 8
                rowSpacing: 8
                TaosField {
                    id: importPath
                    pill: true
                    Layout.fillWidth: true
                    Layout.columnSpan: parent.columns === 2 ? 2 : 1
                    Layout.preferredHeight: 36
                    enabled: page.sounds.decoderAvailable
                    placeholderText: qsTr("Path of a sound file, or drop one here")
                    accessibleName: qsTr("Sound file to import")
                    invalid: drop.containsDrag
                    onAccepted: importBtn.clicked()
                }
                PillButton { big: true;
                    id: importBtn
                    text: qsTr("Import")
                    enabled: page.sounds.decoderAvailable && importPath.text.trim().length > 0
                    onClicked: if (page.sounds.importFile(importPath.text.trim())) importPath.text = ""
                }
                PillButton { big: true;
                    visible: !page.sounds.alertIsDefault
                    text: qsTr("Use theme default")
                    onClicked: page.sounds.useThemeAlert()
                }
            }
        }
    }
    SettingGroup {
        settingId: "sound.events"
        heading: qsTr("Play sounds for")
        Repeater {
            model: page.sounds.events
            SettingRow {
                required property var modelData
                title: modelData.title
                description: ""
                TaosSwitch { label: modelData.title; checked: modelData.enabled; onFlipped: (on) => page.sounds.setEventEnabled(modelData.id, on) }
            }
        }
    }
    SettingGroup {
        heading: qsTr("Stay quiet")
        SettingRow {
            settingId: "sound.quiet"
            title: qsTr("During Do Not Disturb")
            description: qsTr("No system sounds while it is on.")
            TaosSwitch { label: qsTr("Stay quiet during Do Not Disturb"); checked: page.sounds.respectDnd; onFlipped: (on) => page.sounds.setRespectDnd(on) }
        }
        SettingRow {
            linkable: false
            title: qsTr("On the lock screen")
            description: qsTr("Off: system sounds wait until you are signed in.")
            TaosSwitch { label: qsTr("Play sounds on the lock screen"); checked: page.sounds.allowOnLock; onFlipped: (on) => page.sounds.setAllowOnLock(on) }
        }
    }
    PillButton { big: true;
        x: 4
        text: qsTr("Reset sound effects")
        onClicked: page.sounds.resetAll()
        Accessible.description: qsTr("Forgets your sound theme, alert sound, alert volume and event choices. Imported sounds stay.")
    }
}
