// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Settings 1.0

// Notifications: Do Not Disturb, where pop-ups appear, how long they stay and how many show at once, and which apps
// may pop up. The file is taos-toasts' notifications.json; a running taos-toasts follows every change at once.
PageFrame {
    id: page
    sectionId: "notifications"
    readonly property var prefs: Settings.notifications

    Note { visible: !Settings.toastsInstalled; text: qsTr("Pop-ups are not installed on this device. Your choices are saved and apply when they are.") }
    Note { tone: "danger"; text: page.prefs.errorText }
    SettingGroup {
        heading: qsTr("Do Not Disturb")
        SettingRow {
            settingId: "notifications.dnd"
            TaosSwitch { label: qsTr("Do Not Disturb"); checked: page.prefs.dnd; onFlipped: (on) => page.prefs.set("dnd", on) }
        }
    }
    SettingGroup {
        heading: qsTr("Pop-ups")
        SettingRow {
            settingId: "notifications.position"
            Choice {
                label: qsTr("Where they appear")
                options: [{ value: "top-left", label: qsTr("Top left") }, { value: "top-right", label: qsTr("Top right") },
                          { value: "bottom-left", label: qsTr("Bottom left") }, { value: "bottom-right", label: qsTr("Bottom right") }]
                current: page.prefs.position
                onPicked: (v) => page.prefs.set("position", v)
            }
        }
        SettingRow {
            settingId: "notifications.timeout"
            Picker {
                label: qsTr("How long they stay")
                readonly property var choices: [3, 5, 6, 8, 10, 15, 30, 60]
                readonly property var shown: choices.indexOf(page.prefs.timeout) >= 0 ? choices : choices.concat([page.prefs.timeout]).sort((a, b) => a - b)
                model: shown.map((s) => qsTr("%1 seconds").arg(s))
                currentIndex: shown.indexOf(page.prefs.timeout)
                onActivated: (i) => page.prefs.set("timeout", shown[i])
            }
        }
        SettingRow {
            settingId: "notifications.maxVisible"
            Choice {
                label: qsTr("At most on screen")
                options: [{ value: "1", label: "1" }, { value: "2", label: "2" }, { value: "3", label: "3" },
                          { value: "4", label: "4" }, { value: "6", label: "6" }, { value: "8", label: "8" }]
                current: String(page.prefs.maxVisible)
                onPicked: (v) => page.prefs.set("maxVisible", Number(v))
            }
        }
        SettingRow {
            settingId: "notifications.outputs"
            Choice {
                label: qsTr("Show on")
                options: [{ value: "primary", label: qsTr("Main screen") }, { value: "all", label: qsTr("Every screen") }]
                current: page.prefs.outputs
                onPicked: (v) => page.prefs.set("outputs", v)
            }
        }
    }
    SettingGroup {
        settingId: "notifications.apps"
        heading: qsTr("Apps")
        SettingRow {
            settingId: "notifications.apps"
            visible: page.prefs.apps.length === 0
            note: qsTr("Apps appear here after their first notification.")
        }
        Repeater {
            model: page.prefs.apps
            delegate: SettingRow {
                required property var modelData
                title: modelData.name
                description: modelData.muted ? qsTr("Kept in Notifications, never pops up") : qsTr("Pops up")
                linkable: false
                TaosSwitch {
                    label: qsTr("Pop-ups from %1").arg(modelData.name)
                    checked: !modelData.muted
                    onFlipped: (on) => page.prefs.setMuted(modelData.key, !on)
                }
            }
        }
    }
}
