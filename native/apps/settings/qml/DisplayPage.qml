// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "display"
    readonly property var disp: Settings.display
    readonly property var ctl: Settings.display.controller
    phase: disp.state
    message: disp.message
    onRetry: disp.reload()

    // "Keep this setting?" for a refresh rate change: the engine reverts by itself when the time is up.
    property int secondsLeft: ctl.trialSecondsLeft
    Connections { target: page.ctl; function onTrialChanged() { page.secondsLeft = page.ctl.trialSecondsLeft } }
    Timer { running: page.ctl.trialActive; interval: 500; repeat: true; onTriggered: page.secondsLeft = page.ctl.trialSecondsLeft }

    Note { tone: "danger"; text: page.ctl.errorText }

    Rectangle {
        id: keep
        width: parent.width
        visible: page.ctl.trialActive
        height: visible ? keepColumn.implicitHeight + 32 : 0
        radius: Look.radiusGroup
        color: Look.card
        border.width: 2
        border.color: Look.accent
        Accessible.role: Accessible.AlertMessage
        Accessible.name: qsTr("Keep this setting? %1. Going back in %2 seconds.").arg(page.ctl.trialText).arg(page.secondsLeft)
        onVisibleChanged: if (visible) Settings.announce(page, Accessible.name)
        GridLayout {
            id: keepColumn
            x: 18; y: 16
            width: parent.width - 36
            columns: width < 420 ? 1 : 2
            columnSpacing: 12
            rowSpacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                BodyText { Layout.fillWidth: true; text: qsTr("Keep this setting?"); font.weight: Font.DemiBold; Accessible.ignored: true }
                BodyText { Layout.fillWidth: true; text: qsTr("%1. Going back in %2 s.").arg(page.ctl.trialText).arg(page.secondsLeft); color: Look.textSecondary; font.pixelSize: Look.line; Accessible.ignored: true }
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 8
                PillButton { big: true; text: qsTr("Go back"); onClicked: page.ctl.revert() }
                PillButton { id: keepBtn; big: true; variant: "primary"; text: qsTr("Keep"); onClicked: page.ctl.confirm() }
            }
        }
    }

    Repeater {
        model: page.ctl.outputs
        delegate: SettingGroup {
            id: screen
            required property var modelData
            required property int index
            heading: page.ctl.outputs.length > 1 ? modelData.label : qsTr("Screen")
            footnote: modelData.isRecommended ? qsTr("These are the recommended settings for this screen.") : ""
            SettingRow {
                settingId: "display.screen"; linkable: screen.index === 0
                description: modelData.nativeText.length ? qsTr("%1 on %2. The screen's own size is %3.").arg(modelData.modeText).arg(modelData.label).arg(modelData.nativeText) : modelData.modeText
                BodyText { text: modelData.modeText; color: Look.textSecondary; wrapMode: Text.NoWrap }
            }
            SettingRow {
                settingId: "display.refresh"; linkable: screen.index === 0
                visible: modelData.rates.length >= 2
                unavailable: page.ctl.trialActive
                Picker {
                    label: qsTr("Refresh rate")
                    model: modelData.rates
                    textRole: "text"
                    currentIndex: { for (let i = 0; i < modelData.rates.length; ++i) if (modelData.rates[i].current) return i; return -1 }
                    onActivated: (i) => page.ctl.setRefresh(modelData.name, modelData.rates[i].mHz)
                }
            }
            SettingRow {
                settingId: "display.scale"; linkable: screen.index === 0
                Picker {
                    label: qsTr("Size of text and icons")
                    model: modelData.scales
                    currentIndex: modelData.scales.indexOf(modelData.scalePercent)
                    displayText: qsTr("%1%").arg(modelData.scalePercent)
                    onActivated: (i) => page.ctl.setScale(modelData.name, modelData.scales[i] / 100)
                }
            }
            SettingRow {
                settingId: "display.recommended"; linkable: screen.index === 0
                description: modelData.recommendedText
                unavailable: modelData.isRecommended || page.ctl.trialActive
                PillButton { big: true; text: qsTr("Use recommended"); onClicked: page.ctl.useRecommended(modelData.name) }
            }
        }
    }
}
