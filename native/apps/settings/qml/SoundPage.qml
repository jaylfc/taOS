// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

PageBase {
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
    Txt {
        width: parent.width
        visible: page.audio.errorText.length > 0
        text: page.audio.errorText
        color: TaosStyle.danger
        Accessible.role: Accessible.AlertMessage
    }
    Txt {
        width: parent.width
        visible: page.audio.message.length > 0
        text: page.audio.message
        color: TaosStyle.textSecondary
    }
    Group {
        heading: qsTr("Output")
        visible: page.audio.hasOutput
        SRow {
            settingId: "sound.output"
            Picker {
                label: qsTr("Output")
                model: page.audio.outputs
                textRole: "label"
                currentIndex: page.outIdx
                onActivated: (i) => page.audio.selectOutput(page.audio.outputs.data(page.audio.outputs.index(i, 0), Qt.UserRole + 1))
            }
        }
        SRow {
            settingId: "sound.volume"
            description: qsTr("%1%").arg(page.audio.percent)
            SliderCtl { label: qsTr("Volume"); value: page.audio.percent; onChangedByPerson: (v) => page.audio.setPercent(v) }
        }
        SRow {
            settingId: "sound.mute"
            Toggle { label: qsTr("Mute"); checked: page.audio.muted; onFlipped: (on) => page.audio.setMuted(on) }
        }
    }
    Group {
        heading: qsTr("Input")
        visible: page.audio.hasInput
        SRow {
            settingId: "sound.input"
            Picker {
                label: qsTr("Input")
                model: page.audio.inputs
                textRole: "label"
                currentIndex: page.inIdx
                onActivated: (i) => page.audio.selectInput(page.audio.inputs.data(page.audio.inputs.index(i, 0), Qt.UserRole + 1))
            }
        }
        SRow {
            settingId: "sound.inputVolume"
            description: qsTr("%1%").arg(page.audio.inputPercent)
            SliderCtl { label: qsTr("Input volume"); value: page.audio.inputPercent; onChangedByPerson: (v) => page.audio.setInputPercent(v) }
        }
        SRow {
            settingId: "sound.inputMute"
            Toggle { label: qsTr("Mute microphone"); checked: page.audio.inputMuted; onFlipped: (on) => page.audio.setInputMuted(on) }
        }
    }
    Txt {
        width: parent.width
        visible: !page.audio.hasOutput && !page.audio.hasInput
        text: qsTr("No sound devices were found.")
        color: TaosStyle.textSecondary
    }
    Txt {
        width: parent.width
        visible: page.sounds.errorText.length > 0
        text: page.sounds.errorText
        color: TaosStyle.danger
        Accessible.role: Accessible.AlertMessage
    }
    Group {
        heading: qsTr("Sound effects")
        SRow {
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
        SRow {
            settingId: "sound.feedback"
            Toggle { label: qsTr("Play feedback when volume changes"); checked: page.sounds.volumeFeedback; onFlipped: (on) => page.sounds.setVolumeFeedback(on) }
        }
        SRow {
            settingId: "sound.alertVolume"
            description: qsTr("%1% of the output volume").arg(page.sounds.alertVolume)
            SliderCtl { label: qsTr("Alert volume"); value: page.sounds.alertVolume; onChangedByPerson: (v) => page.sounds.setAlertVolume(v) }
        }
    }
    Group {
        heading: qsTr("Alert sound")
        footnote: page.sounds.decoderAvailable ? qsTr("Select a sound to hear it. Imported sounds can be up to 5 MB and 5 seconds.") : qsTr("Importing needs ffmpeg, which is not installed.")
        AlertList { width: parent.width }
        Item {
            width: parent.width
            readonly property bool narrow: width < 480
            height: importGrid.implicitHeight + 24
            Rectangle { anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 16 } height: 1; color: TaosStyle.hairline }
            DropArea {
                id: drop
                anchors.fill: parent
                keys: ["text/uri-list"]
                onDropped: (d) => { if (d.hasUrls && d.urls.length) page.sounds.importFile(d.urls[0].toString().replace("file://", "")) }
            }
            GridLayout {
                id: importGrid
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 16; rightMargin: 16 }
                columns: parent.narrow ? 2 : 4
                columnSpacing: 8
                rowSpacing: 8
                C.TextField {
                    id: importPath
                    TouchTarget {}
                    Layout.fillWidth: true
                    Layout.columnSpan: parent.columns === 2 ? 2 : 1
                    Layout.preferredHeight: 32
                    enabled: page.sounds.decoderAvailable
                    placeholderText: qsTr("Path of a sound file, or drop one here")
                    color: TaosStyle.text
                    placeholderTextColor: TaosStyle.textTertiary
                    selectionColor: TaosStyle.selection
                    selectedTextColor: TaosStyle.text
                    font.family: "Inter"
                    font.pixelSize: TaosStyle.bodySize
                    Accessible.name: qsTr("Sound file to import")
                    Accessible.role: Accessible.EditableText
                    background: Rectangle {
                        radius: 7
                        color: TaosStyle.track
                        border.width: importPath.activeFocus || drop.containsDrag ? 2 : 1
                        border.color: importPath.activeFocus || drop.containsDrag ? TaosStyle.focusRing : TaosStyle.hairline
                    }
                    onAccepted: importBtn.clicked()
                }
                Btn {
                    id: importBtn
                    text: qsTr("Import")
                    enabled: page.sounds.decoderAvailable && importPath.text.trim().length > 0
                    onClicked: if (page.sounds.importFile(importPath.text.trim())) importPath.text = ""
                }
                Btn {
                    visible: !page.sounds.alertIsDefault
                    text: qsTr("Use theme default")
                    onClicked: page.sounds.useThemeAlert()
                }
            }
        }
    }
    Group {
        heading: qsTr("Play sounds for")
        Repeater {
            model: page.sounds.events
            SRow {
                required property var modelData
                title: modelData.title
                description: ""
                Toggle { label: modelData.title; checked: modelData.enabled; onFlipped: (on) => page.sounds.setEventEnabled(modelData.id, on) }
            }
        }
    }
    Group {
        heading: qsTr("Stay quiet")
        SRow {
            settingId: "sound.quiet"
            title: qsTr("During Do Not Disturb")
            description: qsTr("No system sounds while it is on.")
            Toggle { label: qsTr("Stay quiet during Do Not Disturb"); checked: page.sounds.respectDnd; onFlipped: (on) => page.sounds.setRespectDnd(on) }
        }
        SRow {
            linkable: false
            title: qsTr("On the lock screen")
            description: qsTr("Off: system sounds wait until you are signed in.")
            Toggle { label: qsTr("Play sounds on the lock screen"); checked: page.sounds.allowOnLock; onFlipped: (on) => page.sounds.setAllowOnLock(on) }
        }
    }
    Btn {
        text: qsTr("Reset sound effects")
        onClicked: page.sounds.resetAll()
        Accessible.description: qsTr("Forgets your sound theme, alert sound, alert volume and event choices. Imported sounds stay.")
    }
}
