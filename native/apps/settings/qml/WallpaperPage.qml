// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0
import Taos.Wallpaper 1.0

PageBase {
    id: page
    sectionId: "wallpaper"
    readonly property var wallpaperMgr: Settings.wallpaper

    Group {
        heading: qsTr("Wallpaper")
        SRow {
            settingId: "wallpaper.type"
            Segmented {
                label: qsTr("Type")
                options: [{ value: "static", label: qsTr("Static") }, { value: "live", label: qsTr("Live") }]
                current: page.wallpaperMgr.wallpaperKind
                onPicked: (v) => {
                    if (page.wallpaperMgr.setWallpaperKind(v)) Settings.announce(page, qsTr("Wallpaper type: %1").arg(v))
                }
            }
        }
        SRow {
            settingId: "wallpaper.livePreview"
            Note {
                label: qsTr("Live preview")
                description: qsTr("Show a live preview of the selected wallpaper in the picker")
            }
            Switch {
                checked: page.wallpaperMgr.livePreview
                onCheckedChanged: page.wallpaperMgr.setLivePreview(checked)
            }
        }
    }

    Group {
        heading: qsTr("Live wallpapers")
        visible: page.wallpaperMgr.wallpaperKind === "live"

        Flow {
            id: liveFlow
            width: parent.width
            spacing: 12
            Repeater {
                model: page.wallpaperMgr.availableLiveWallpapers
                delegate: FocusScope {
                    id: liveCard
                    required property var modelData
                    width: 160; height: 140
                    activeFocusOnTab: true
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: modelData.name
                    Accessible.checked: modelData.id === page.wallpaperMgr.currentLiveWallpaper
                    Keys.onReturnPressed: pick()
                    Keys.onSpacePressed: pick()
                    function pick() {
                        if (page.wallpaperMgr.setCurrentLiveWallpaper(modelData.id)) {
                            Settings.announce(page, qsTr("Live wallpaper: %1").arg(modelData.name))
                        }
                    }

                    ShaderWallpaperItem {
                        id: previewShader
                        width: parent.width
                        height: 100
                        radius: 8
                        shaderPath: modelData.shaderUrl
                        params: modelData.defaultParams
                        paused: false
                        frameCap: 30
                    }
                    Txt {
                        y: 108; width: parent.width
                        text: modelData.name
                        font.pixelSize: 12
                        font.weight: modelData.id === page.wallpaperMgr.currentLiveWallpaper ? Font.DemiBold : Font.Normal
                        horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight; wrapMode: Text.NoWrap
                    }
                    Rectangle {
                        anchors.fill: parent; anchors.margins: -3
                        radius: 11; color: "transparent"
                        border.width: liveCard.activeFocus ? 2 : (modelData.id === page.wallpaperMgr.currentLiveWallpaper ? 2 : 0)
                        border.color: modelData.id === page.wallpaperMgr.currentLiveWallpaper ? TaosStyle.accent : TaosStyle.focusRing
                    }
                    MouseArea { anchors.fill: parent; onClicked: { liveCard.forceActiveFocus(); liveCard.pick() } }
                }
            }
        }
    }

    Group {
        heading: qsTr("Parameters")
        visible: page.wallpaperMgr.wallpaperKind === "live" && page.wallpaperMgr.currentLiveWallpaperParams.length > 0
        Repeater {
            model: page.wallpaperMgr.currentLiveWallpaperParams
            delegate: SRow {
                required property var modelData
                label: modelData.label
                SliderCtl {
                    value: modelData.value
                    min: modelData.min
                    max: modelData.max
                    step: modelData.step
                    onValueChanged: page.wallpaperMgr.setLiveWallpaperParam(modelData.key, value)
                }
            }
        }
    }

    Group {
        heading: qsTr("Performance")
        SRow {
            settingId: "wallpaper.frameCap"
            Segmented {
                label: qsTr("Frame rate cap")
                options: [{ value: 30, label: qsTr("30 FPS") }, { value: 60, label: qsTr("60 FPS") }]
                current: page.wallpaperMgr.frameCap
                onPicked: (v) => page.wallpaperMgr.setFrameCap(v)
            }
        }
        SRow {
            settingId: "wallpaper.pauseOnBattery"
            Toggle {
                label: qsTr("Pause on battery saver")
                checked: page.wallpaperMgr.pauseOnBattery
                onCheckedChanged: page.wallpaperMgr.setPauseOnBattery(checked)
            }
        }
        SRow {
            settingId: "wallpaper.reduceEffects"
            Toggle {
                label: qsTr("Reduce effects (low power)")
                checked: page.wallpaperMgr.reduceEffects
                onCheckedChanged: page.wallpaperMgr.setReduceEffects(checked)
            }
        }
    }

    Group {
        heading: qsTr("Manage")
        SRow {
            settingId: "wallpaper.install"
            Btn {
                text: qsTr("Install wallpaper package…")
                onClicked: page.wallpaperMgr.requestInstall()
            }
        }
        SRow {
            settingId: "wallpaper.remove"
            visible: page.wallpaperMgr.currentLiveWallpaper !== "" && page.wallpaperMgr.isUserInstalled(page.wallpaperMgr.currentLiveWallpaper)
            Btn {
                text: qsTr("Remove this wallpaper")
                color: TaosStyle.danger
                onClicked: page.wallpaperMgr.removeCurrentLiveWallpaper()
            }
        }
    }
}
