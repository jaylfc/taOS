// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "dock"
    readonly property var dock: Settings.dock

    Note { text: page.dock.dockInstalled ? "" : qsTr("The dock is not installed on this device. Your choices are saved and apply when it is.") }
    Note { tone: "danger"; text: page.dock.errorText }
    SettingGroup {
        heading: qsTr("Placement")
        SettingRow {
            settingId: "dock.position"
            Choice {
                label: qsTr("Position on screen")
                options: [{ value: "bottom", label: qsTr("Bottom") }, { value: "left", label: qsTr("Left") }, { value: "right", label: qsTr("Right") }]
                current: page.dock.position
                onPicked: (v) => page.dock.set("position", v)
            }
        }
        SettingRow {
            settingId: "dock.attached"
            TaosSwitch { label: qsTr("Attached to the edge"); checked: page.dock.attached; onFlipped: (on) => page.dock.set("attached", on) }
        }
        SettingRow {
            settingId: "dock.autohide"
            TaosSwitch { label: qsTr("Hide automatically"); checked: page.dock.autohide; onFlipped: (on) => page.dock.set("autohide", on) }
        }
        SettingRow {
            settingId: "dock.hideInTiling"
            TaosSwitch { label: qsTr("Hide in tiling mode"); checked: page.dock.hideInTiling; onFlipped: (on) => page.dock.set("hideInTiling", on) }
        }
    }
    SettingGroup {
        heading: qsTr("Icons")
        SettingRow {
            settingId: "dock.size"
            Choice {
                label: qsTr("Icon size")
                options: [{ value: "small", label: qsTr("Small") }, { value: "medium", label: qsTr("Medium") }, { value: "large", label: qsTr("Large") }]
                current: page.dock.size
                onPicked: (v) => page.dock.set("size", v)
            }
        }
        SettingRow {
            settingId: "dock.magnify"
            TaosSwitch { label: qsTr("Magnification"); checked: page.dock.magnify; onFlipped: (on) => page.dock.set("magnify", on) }
        }
    }
}
