// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "desktop"
    readonly property var desk: Settings.desktop
    // looked up when the page is made and each time it is shown again: a keyboard may have been connected since
    property bool shortcutsApply: Settings.catalog.shortcutsApply()
    onVisibleChanged: if (visible) shortcutsApply = Settings.catalog.shortcutsApply()

    Note { tone: "danger"; text: page.desk.errorText }
    SettingGroup {
        heading: qsTr("Windows")
        footnote: qsTr("Applies to new windows and to workspaces that have no choice of their own. Change one workspace with Super + Shift + T.")
        SettingRow {
            settingId: "desktop.mode"
            Choice {
                label: qsTr("Window style")
                options: [{ value: "desktop", label: qsTr("Desktop") }, { value: "tiling", label: qsTr("Tiling") }]
                current: page.desk.defaultMode
                onPicked: (v) => page.desk.setDefaultMode(v)
            }
        }
        Repeater {
            model: page.desk.workspaces
            delegate: SettingRow {
                required property var modelData
                title: qsTr("Workspace %1").arg(modelData.name)
                description: modelData.mode === "tiling" ? qsTr("Tiling, its own choice") : qsTr("Desktop, its own choice")
                PillButton { big: true; text: qsTr("Use the default"); onClicked: page.desk.useDefaultFor(modelData.name) }
            }
        }
    }
    SettingGroup {
        id: keys
        settingId: "desktop.shortcuts"
        visible: page.shortcutsApply
        heading: qsTr("Keyboard shortcuts")
        footnote: qsTr("These are fixed for now.")
        Repeater {
            model: Settings.shortcuts
            delegate: SettingRow {
                required property var modelData
                title: modelData.action
                BodyText {
                    text: modelData.keys
                    color: Look.textSecondary
                    wrapMode: Text.NoWrap
                }
            }
        }
    }
}
