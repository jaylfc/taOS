// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "appearance"
    readonly property var themes: Settings.themes

    function setMode(v, words) { if (themes.setMode(v)) Settings.announce(page, qsTr("Appearance: %1").arg(words)) }
    function setWallpaper(id, words) { if (themes.setWallpaper(id)) Settings.announce(page, qsTr("Wallpaper: %1").arg(words)) }

    SettingGroup {
        settingId: "appearance.mode"
        plain: true
        Flow {
            id: modes
            width: parent.width
            spacing: 14
            // three side by side, down to a phone's width
            readonly property int tileWidth: Math.min(212, Math.floor((width - 2 * spacing) / 3))
            Repeater {
                model: [{ value: "dark", label: qsTr("Dark") }, { value: "light", label: qsTr("Light") }, { value: "auto", label: qsTr("Follow the day") }]
                delegate: ModePreview {
                    required property var modelData
                    width: modes.tileWidth
                    mode: modelData.value
                    text: modelData.label
                    chosen: page.themes.mode === modelData.value
                    onChose: page.setMode(modelData.value, modelData.label)
                }
            }
        }
    }

    SettingGroup {
        settingId: "appearance.wallpaper"
        heading: qsTr("Wallpaper")
        plain: true
        WallpaperFlow {
            label: qsTr("Wallpaper")
            themeTile: true
            themeDetail: page.themes.themeWallpaperTitle
            themePicture: page.themes.themeWallpaperPreview
            themeChosen: page.themes.wallpaperChoice === "theme"
            pictures: page.themes.wallpapers
            onChose: (id, words) => page.setWallpaper(id, words)
        }
    }

    SettingGroup {
        visible: page.themes.wallpaperNameChoice
        SettingRow {
            settingId: "appearance.wallpaperName"
            Choice {
                objectName: "wallpaper-name"
                label: qsTr("taOS name on the wallpaper")
                options: [{ value: "with", label: qsTr("With") }, { value: "without", label: qsTr("Without") }]
                current: page.themes.wallpaperNamed ? "with" : "without"
                onPicked: (v) => {
                    if (page.themes.setWallpaperNamed(v === "with"))
                        Settings.announce(page, v === "with" ? qsTr("Wallpaper with the taOS name") : qsTr("Wallpaper without the taOS name"))
                }
            }
        }
    }

    LockPictureGroup { announcer: page }

    SettingGroup {
        SettingRow {
            settingId: "appearance.theme"
            title: qsTr("Theme")
            Flow {
                id: discs
                Layout.fillWidth: parent.stackedRow
                Layout.preferredWidth: Math.min(page.themes.themes.length * 76, 320)
                spacing: 4
                Repeater {
                    model: page.themes.themes
                    delegate: ThemeDisc {
                        required property var modelData
                        theme: modelData
                        onChose: if (page.themes.setTheme(modelData.id)) Settings.announce(page, qsTr("Theme: %1").arg(modelData.name))
                    }
                }
            }
        }
        SettingRow {
            settingId: "appearance.palette"
            title: qsTr("Palette")
            Flow {
                id: palettes
                Layout.fillWidth: parent.stackedRow
                Layout.preferredWidth: Math.min(page.themes.palettes.length * 76, 420)
                spacing: 4
                Repeater {
                    model: page.themes.palettes
                    delegate: ThemeDisc {
                        required property var modelData
                        theme: modelData
                        kind: qsTr("Palette")
                        onChose: if (page.themes.setPalette(modelData.id)) Settings.announce(page, qsTr("Palette: %1").arg(modelData.name))
                    }
                }
            }
        }
        SettingRow {
            settingId: "appearance.windowButtons"
            Choice {
                label: qsTr("Window buttons")
                options: [{ value: "left", label: qsTr("Left") }, { value: "right", label: qsTr("Right") }, { value: "theme", label: qsTr("Follow theme") }]
                current: page.themes.windowButtonsChoice
                onPicked: (v) => {
                    if (page.themes.setWindowButtons(v)) Settings.announce(page, qsTr("Window buttons: %1").arg(v))
                }
            }
        }
        SettingRow {
            settingId: "appearance.reduceMotion"
            unavailable: true
            note: qsTr("Coming soon. It is not stored per person yet.")
            TaosSwitch { label: qsTr("Reduce motion") }
        }
    }
}
