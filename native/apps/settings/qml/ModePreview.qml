// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import Taos.Settings 1.0

// Dark, Light or Follow the day as a small picture of the desktop: the current wallpaper of that variant, a window and
// the dock in its colours. "auto" is the light one with the dark one cut in along a slant.
C.AbstractButton {
    id: tile
    property string mode: "dark"
    property bool chosen: false
    property color backdrop: Look.ground
    // read again whenever the theme, its options or the wallpaper change
    readonly property var dark: seen(Settings.themes.themeId, Settings.themes.wallpaperId, Settings.themes.options, "dark")
    readonly property var light: seen(Settings.themes.themeId, Settings.themes.wallpaperId, Settings.themes.options, "light")
    function seen(theme, wallpaper, options, variant) { return Settings.modePreview(variant) }
    readonly property string darkWallpaper: dark.wallpaper || ""
    readonly property string lightWallpaper: light.wallpaper || ""
    readonly property color darkGround: dark.ground || "transparent"
    readonly property color lightGround: light.ground || "transparent"
    signal chose()

    objectName: "modePreview-" + mode
    implicitWidth: 212
    implicitHeight: art.height + 30
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: text
    Accessible.checked: chosen
    Accessible.onPressAction: chose()
    onClicked: chose()
    Keys.onReturnPressed: chose()
    background: null

    component Desktop: Item {
        property var colours: ({})
        Rectangle { anchors.fill: parent; color: parent.colours.ground || "transparent" }
        Image {
            anchors.fill: parent
            source: parent.colours.wallpaper || ""
            sourceSize.width: 424
            fillMode: Image.PreserveAspectCrop
            clip: true             // a crop paints outside its box
            asynchronous: true
        }
        Rectangle {
            x: parent.width * 0.19; y: parent.height * 0.17
            width: parent.width * 0.62; height: parent.height * 0.5
            radius: 6
            color: parent.colours.surface || "transparent"
            readonly property var colours: parent.colours
            Rectangle { width: parent.width * 0.3; height: parent.height; radius: 6; color: parent.colours.text || "transparent"; opacity: 0.1 }
            Rectangle { x: parent.width * 0.38; y: 10; width: parent.width * 0.4; height: 5; radius: 3; color: parent.colours.text || "transparent"; opacity: 0.5 }
            Rectangle { x: parent.width * 0.38; y: 21; width: parent.width * 0.52; height: 5; radius: 3; color: parent.colours.text || "transparent"; opacity: 0.25 }
            Rectangle { x: parent.width * 0.38; y: parent.height - 16; width: parent.width * 0.22; height: 8; radius: 4; color: parent.colours.accent || "transparent" }
        }
        Rectangle {
            x: parent.width * 0.3; width: parent.width * 0.4
            height: 13; y: parent.height * 0.93 - height
            radius: 6
            color: parent.colours.surface || "transparent"
        }
    }

    contentItem: Item {
        Item {
            id: art
            width: tile.width
            height: Math.round(width * 132 / 212)
            Item {
                anchors { fill: parent; margins: 3 }
                Desktop { anchors.fill: parent; colours: tile.mode === "dark" ? tile.dark : tile.light }
                // the slant of "follow the day": the dark desktop right of a line from 56 to 44 percent, drawn in thin
                // strips because the software renderer clips to straight rectangles only
                Item {
                    id: slant
                    anchors.fill: parent
                    visible: tile.mode === "auto"
                    Repeater {
                        model: tile.mode === "auto" ? Math.max(0, Math.ceil(slant.height / 3)) : 0
                        delegate: Item {
                            required property int index
                            x: Math.round(slant.width * (0.56 - 0.12 * (index * 3) / Math.max(1, slant.height)))
                            y: index * 3
                            width: slant.width - x
                            height: Math.min(3, slant.height - y)
                            clip: true
                            Desktop { x: -parent.x; y: -parent.y; width: slant.width; height: slant.height; colours: tile.dark }
                        }
                    }
                }
                CornerCaps { radius: 11; color: tile.backdrop; bottomLeft: true; bottomRight: true }
            }
            Rectangle {
                anchors.fill: parent
                radius: 14
                color: "transparent"
                border.width: tile.chosen ? 2 : 0
                border.color: Look.accent
            }
            Rectangle {
                anchors { fill: parent; margins: -3 }
                radius: 17
                color: "transparent"
                border.width: tile.visualFocus ? 2 : 0
                border.color: Look.focusRing
            }
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: art.height + 8
            spacing: 5
            Glyph { visible: tile.chosen; name: "check"; size: 14; stroke: 2.4; color: Look.accent; anchors.verticalCenter: parent.verticalCenter }
            TaosText {
                text: tile.text
                font.pixelSize: Look.line
                font.weight: tile.chosen ? Font.DemiBold : Font.Normal
            }
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
