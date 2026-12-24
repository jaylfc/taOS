// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts
import "../qml"

// toastshot's stage: the person's wallpaper (or the theme ground), a strip where the bar sits, and the toast stack
// in its corner, the way the layer surface places it.
Item {
    id: scene
    property int barHeight: 40
    property string wallpaper: Theme.wallpaperPath
    Rectangle { anchors.fill: parent; color: Theme.ground }
    Image {
        anchors.fill: parent
        source: scene.wallpaper.length ? "file://" + scene.wallpaper : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: false
    }
    Rectangle { width: parent.width; height: scene.barHeight; color: Theme.barBackground }
    ToastStack {
        id: stack
        screenWidth: scene.width
        width: implicitWidth
        height: implicitHeight
        x: position.indexOf("left") > 0 ? edgeMargin : scene.width - width - edgeMargin
        y: position.indexOf("bottom") === 0 ? scene.height - height - 8 : scene.barHeight + 8
    }
}
