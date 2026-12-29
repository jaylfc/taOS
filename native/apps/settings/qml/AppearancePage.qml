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
        Item {
            width: parent.width
            implicitHeight: wpFlow.implicitHeight + 8
            Flow {
                id: wpFlow
                objectName: "wallpaper-flow"
                y: 4
                width: parent.width
                spacing: 12
                // At phone width (< 420 px, covering 360 and 412), fit two tiles per row; on wider screens, 105 px tiles.
                readonly property int tileWidth: width < 420 ? Math.max(100, Math.floor((width - spacing) / 2)) : 105
                readonly property int tileHeight: Math.round(tileWidth * 66 / 105)

                WallpaperTile {
                    objectName: "wallpaper-tile-theme"
                    width: wpFlow.tileWidth; height: wpFlow.tileHeight
                    title: qsTr("Follow theme")
                    badge: title
                    detail: page.themes.themeWallpaperTitle
                    picture: page.themes.themeWallpaperPreview
                    chosen: page.themes.wallpaperChoice === "theme"
                    onChose: page.setWallpaper("theme", qsTr("follow theme"))
                }
                Repeater {
                    model: page.themes.wallpapers
                    delegate: WallpaperTile {
                        required property var modelData
                        objectName: "wallpaper-tile-" + modelData.picture
                        width: wpFlow.tileWidth; height: wpFlow.tileHeight
                        title: modelData.title
                        picture: modelData.preview
                        chosen: modelData.current
                        onChose: page.setWallpaper(modelData.id, modelData.title)
                    }
                }
            }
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

    SettingGroup {
        SettingRow {
            settingId: "appearance.theme"
            title: qsTr("Colours")
            Flow {
                id: discs
                Layout.fillWidth: parent.stackedRow
                Layout.preferredWidth: Math.min(page.themes.themes.length * 68, 320)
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
