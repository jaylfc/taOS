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
        heading: qsTr("Sections")
        SettingRow {
            id: sections
            property bool silent: false      // the last press reached no dock
            settingId: "dock.sections"
            note: silent ? qsTr("The dock is not running.") : ""
            noteTone: silent ? "danger" : "neutral"
            PillButton { text: qsTr("Customise"); onClicked: sections.silent = !page.dock.customise() }
        }
    }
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
            settingId: "dock.minimiseIntoIcon"
            TaosSwitch { label: qsTr("Minimise windows into app icon"); checked: page.dock.minimiseIntoIcon; onFlipped: (on) => page.dock.set("minimiseIntoIcon", on) }
        }
        SettingRow {
            settingId: "dock.hideInTiling"
            TaosSwitch { label: qsTr("Hide in tiling mode"); checked: page.dock.hideInTiling; onFlipped: (on) => page.dock.set("hideInTiling", on) }
        }
    }
    SettingGroup {
        heading: qsTr("Window previews")
        SettingRow {
            settingId: "dock.previews"
            TaosSwitch { label: qsTr("Show window previews"); checked: page.dock.previews; onFlipped: (on) => page.dock.set("previews", on) }
        }
        SettingRow {
            settingId: "dock.previewPictures"
            TaosSwitch { label: qsTr("Live pictures of the windows"); checked: page.dock.previewPictures; enabled: page.dock.previews; onFlipped: (on) => page.dock.set("previewPictures", on) }
        }
        SettingRow {
            settingId: "dock.previewDelay"
            Choice {
                label: qsTr("Preview delay")
                options: [{ value: "200", label: qsTr("Short") }, { value: "450", label: qsTr("Normal") }, { value: "900", label: qsTr("Long") }]
                current: page.dock.previewDelay <= 300 ? "200" : page.dock.previewDelay <= 650 ? "450" : "900"   // the nearest, if set by hand
                onPicked: (v) => page.dock.set("previewDelay", v)
            }
        }
    }
    SettingGroup {
        heading: qsTr("Icons")
        SettingRow {
            settingId: "dock.size"
            DockSlider { key: "size"; label: qsTr("Icon size"); from: 20; to: 64; value: page.dock.size; lowText: qsTr("Small"); highText: qsTr("Large") }
        }
        SettingRow {
            settingId: "dock.magnify"
            DockSlider { key: "magnify"; label: qsTr("Magnification"); value: page.dock.magnify; lowText: qsTr("Off"); highText: qsTr("Large") }
        }
    }
}
