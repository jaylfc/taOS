// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Settings 1.0

// Appearance > Lock screen: the desktop's picture (the standard), or a picture of its own.
Column {
    id: group
    property Item announcer: null   // the page: announcements are spoken for it
    readonly property var themes: Settings.themes
    readonly property bool own: themes.lockWallpaperOwn

    width: parent ? parent.width : 400
    spacing: 12

    SettingGroup {
        SettingRow {
            settingId: "appearance.lockPicture"
            note: group.themes.lockWallpaperMissing ? qsTr("Your picture is no longer installed. The desktop picture shows.") : ""
            noteTone: group.themes.lockWallpaperMissing ? "warning" : "neutral"
            Choice {
                objectName: "lock-picture"
                label: qsTr("Lock screen picture")
                options: [{ value: "same", label: qsTr("Same as the desktop") }, { value: "own", label: qsTr("Own picture") }]
                current: group.own ? "own" : "same"
                onPicked: (v) => {
                    if (group.themes.setLockWallpaperOwn(v === "own"))
                        Settings.announce(group.announcer, v === "own" ? qsTr("Lock screen: own picture") : qsTr("Lock screen: same as the desktop"))
                }
            }
        }
    }

    WallpaperFlow {
        visible: group.own
        name: "lock"
        label: qsTr("Lock screen pictures")
        pictures: group.themes.lockWallpapers
        onChose: (id, words) => { if (group.themes.setLockWallpaper(id)) Settings.announce(group.announcer, qsTr("Lock screen picture: %1").arg(words)) }
    }

    SettingGroup {
        visible: group.own && group.themes.lockWallpaperNameChoice
        SettingRow {
            title: qsTr("taOS name on the lock screen")
            description: qsTr("Show the picture with or without the taOS name.")
            Choice {
                objectName: "lock-name"
                label: qsTr("taOS name on the lock screen")
                options: [{ value: "with", label: qsTr("With") }, { value: "without", label: qsTr("Without") }]
                current: group.themes.lockWallpaperNamed ? "with" : "without"
                onPicked: (v) => {
                    if (group.themes.setLockWallpaperNamed(v === "with"))
                        Settings.announce(group.announcer, v === "with" ? qsTr("Lock screen with the taOS name") : qsTr("Lock screen without the taOS name"))
                }
            }
        }
    }
}
