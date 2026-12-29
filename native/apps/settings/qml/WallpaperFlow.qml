// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Settings 1.0

// The picture picker of Appearance, for the desktop and for the lock screen: one tile per picture, the chosen one
// ringed. `themeTile` puts "Follow theme" first. `name` starts the objectNames ("<name>-flow", "<name>-tile-<id>").
Item {
    id: picker
    property string name: "wallpaper"
    property string label: ""
    property var pictures: []
    property bool themeTile: false
    property string themeDetail: ""
    property string themePicture: ""
    property bool themeChosen: false
    signal chose(string id, string words)

    width: parent ? parent.width : 400
    implicitHeight: flow.implicitHeight + 8
    Accessible.role: Accessible.Grouping
    Accessible.name: label

    Flow {
        id: flow
        objectName: picker.name + "-flow"
        y: 4
        width: parent.width
        spacing: 12
        // At phone width (< 420 px, covering 360 and 412), fit two tiles per row; on wider screens, 105 px tiles.
        readonly property int tileWidth: width < 420 ? Math.max(100, Math.floor((width - spacing) / 2)) : 105
        readonly property int tileHeight: Math.round(tileWidth * 66 / 105)

        WallpaperTile {
            visible: picker.themeTile
            objectName: picker.name + "-tile-theme"
            width: flow.tileWidth; height: flow.tileHeight
            title: qsTr("Follow theme")
            badge: title
            detail: picker.themeDetail
            picture: picker.themePicture
            chosen: picker.themeChosen
            onChose: picker.chose("theme", qsTr("follow theme"))
        }
        Repeater {
            model: picker.pictures
            delegate: WallpaperTile {
                required property var modelData
                objectName: picker.name + "-tile-" + modelData.picture
                width: flow.tileWidth; height: flow.tileHeight
                title: modelData.title
                picture: modelData.preview
                chosen: modelData.current
                onChose: picker.chose(modelData.id, modelData.title)
            }
        }
    }
}
