// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Settings 1.0
import Taos.Style 1.0

// Notifications: Do Not Disturb, where pop-ups appear, how long they stay and how many show at once, and which apps
// may pop up. The file is taos-toasts' notifications.json; a running taos-toasts follows every change at once.
PageBase {
    id: page
    sectionId: "notifications"
    readonly property var prefs: Settings.notifications

    Txt {
        width: parent.width
        visible: !Settings.toastsInstalled
        text: qsTr("Pop-ups are not installed on this device. Your choices are saved and apply when they are.")
        color: TaosStyle.textSecondary
        font.pixelSize: 12
    }
    Txt {
        width: parent.width
        visible: page.prefs.errorText.length > 0
        text: page.prefs.errorText
        color: TaosStyle.danger
        Accessible.role: Accessible.AlertMessage
    }
    Group {
        heading: qsTr("Do Not Disturb")
        SRow {
            settingId: "notifications.dnd"
            Toggle { label: qsTr("Do Not Disturb"); checked: page.prefs.dnd; onFlipped: (on) => page.prefs.set("dnd", on) }
        }
    }
    Group {
        heading: qsTr("Pop-ups")
        SRow {
            settingId: "notifications.position"
            Segmented {
                label: qsTr("Where they appear")
                options: [{ value: "top-left", label: qsTr("Top left") }, { value: "top-right", label: qsTr("Top right") },
                          { value: "bottom-left", label: qsTr("Bottom left") }, { value: "bottom-right", label: qsTr("Bottom right") }]
                current: page.prefs.position
                onPicked: (v) => page.prefs.set("position", v)
            }
        }
        SRow {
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
        SRow {
            settingId: "notifications.maxVisible"
            Segmented {
                label: qsTr("At most on screen")
                options: [{ value: "1", label: "1" }, { value: "2", label: "2" }, { value: "3", label: "3" },
                          { value: "4", label: "4" }, { value: "6", label: "6" }, { value: "8", label: "8" }]
                current: String(page.prefs.maxVisible)
                onPicked: (v) => page.prefs.set("maxVisible", Number(v))
            }
        }
        SRow {
            settingId: "notifications.outputs"
            Segmented {
                label: qsTr("Show on")
                options: [{ value: "primary", label: qsTr("Main screen") }, { value: "all", label: qsTr("Every screen") }]
                current: page.prefs.outputs
                onPicked: (v) => page.prefs.set("outputs", v)
            }
        }
    }
    Group {
        heading: qsTr("Apps")
        SRow {
            settingId: "notifications.apps"
            visible: page.prefs.apps.length === 0
            note: qsTr("Apps appear here after their first notification.")
        }
        Repeater {
            model: page.prefs.apps
            delegate: SRow {
                required property var modelData
                title: modelData.name
                description: modelData.muted ? qsTr("Kept in Notifications, never pops up") : qsTr("Pops up")
                linkable: false
                Toggle {
                    label: qsTr("Pop-ups from %1").arg(modelData.name)
                    checked: !modelData.muted
                    onFlipped: (on) => page.prefs.setMuted(modelData.key, !on)
                }
            }
        }
    }
}
