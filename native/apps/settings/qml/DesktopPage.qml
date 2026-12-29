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
        id: topBar
        readonly property var bar: Settings.bar
        heading: qsTr("Top bar")
        SettingRow {
            settingId: "desktop.barMenus"
            TaosSwitch { label: qsTr("App menus in the top bar"); checked: topBar.bar.globalMenu; onFlipped: (on) => topBar.bar.globalMenu = on }
        }
        SettingRow {
            settingId: "desktop.foreignMenus"
            unavailable: !topBar.bar.globalMenu
            TaosSwitch { label: qsTr("Menus of other programs too"); checked: topBar.bar.foreignMenus; onFlipped: (on) => topBar.bar.foreignMenus = on }
        }
        SettingRow {
            settingId: "desktop.statusIcons"
            TaosSwitch { label: qsTr("Status icons in the top bar"); checked: topBar.bar.statusIcons; onFlipped: (on) => topBar.bar.statusIcons = on }
        }
        // The order of the icons the bar has seen, first at the left.
        Repeater {
            model: topBar.bar.statusIcons ? topBar.bar.statusOrder : []
            delegate: SettingRow {
                id: place
                required property string modelData
                required property int index
                // The program's name where it is known, its id otherwise.
                readonly property string name: topBar.bar.statusNames[modelData] || modelData
                title: name
                Row {
                    spacing: 6
                    PillButton {
                        text: qsTr("Earlier")
                        Accessible.name: qsTr("Move %1 earlier").arg(place.name)
                        enabled: place.index > 0
                        onClicked: topBar.bar.move(topBar.bar.statusOrder, place.modelData, -1)
                    }
                    PillButton {
                        text: qsTr("Later")
                        Accessible.name: qsTr("Move %1 later").arg(place.name)
                        enabled: place.index < topBar.bar.statusOrder.length - 1
                        onClicked: topBar.bar.move(topBar.bar.statusOrder, place.modelData, 1)
                    }
                }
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
